"""#1963 Slack + dot acceptance: the owner's scenarios, one table (scenario, works / NOT WORKING / PENDING, evidence, reason).
Run: python3 tools/runner/slack_accept.py [--live] [--deliver --as inspector (needs --live or --report PATH)] [--report PATH]      exit 0 ONLY when every row works
Default = the real wired bridge on fake Slack events with the real event shapes (what CI runs, nothing leaves the machine).
--live (executor, on the PC that runs the bridge) = every scenario against the REAL bridge (the real .runs, never a temp folder): the factory side queues
real requests, asks the dot (one REQ post) to do its part, and reads the proof from the bridge's own log and state (this run's own request ids).
Scenario 6 (the owner asks the dot for status) is read from the dot channel in Slack. PENDING = waits for someone (never counted as works, exit 1).
--deliver --as inspector needs --live or --report PATH (#1976): with --live the live table, with --report PATH (no --live) that file's text; never the offline simulation. The table goes to the owner as a console notice and as a Slack DM (the same short text). Neutral text only: no names, no play data."""
import argparse, json, os, re, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
REAL_RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")      # #1963 the bridge's real folder, taken BEFORE the temp default below: --live and --deliver use it
os.environ.setdefault("OREN_TEST", "1"); os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp(prefix="runs-accept-"))      # the fake run never touches the real .runs
sys.path.insert(0, str(HERE))
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper (no console window)
import slack_bridge as B, slack_fakes as E

ROY, DOT_CH, OWNER, CMAIN = E.ROY, E.DOT_CH, E.OWNER, "CMAIN"
DOT = ROY      # the live setup (#1873, #1899): the dot is ONE account, dot_id = roy_id (the e2e fixture uses two ids)
OK, BAD, WAIT = "works", "NOT WORKING", "PENDING"

def real_io(runs=None):
    """slack_io pointed at the real runs folder (its paths are fixed at import, and the fake run's import saw the temp folder). -> the module."""
    import slack_io as IO
    r = Path(runs or REAL_RUNS)
    IO.RUNS, IO.BEAT, IO.OUTBOX, IO.FLAGS, IO.LOG = r, r / "slack_bridge.beat", r / "slack_outbox", r / "slack_flags.log", r / "slack_bridge.log"
    IO.STATE, IO.BOARD = r / "slack_state.json", r / "inspector_mod.json"
    return IO

def wired(clk):
    """The bridge wired like the live process, with the dot as ONE account (dot_id = roy_id). -> (bridge, hc, slack, flags)"""
    hc, flags, slack = [], [], E.FakeSlack(); slack.clock = clk
    conf = B.Conf("xoxb-fake", "xapp-fake", OWNER, CMAIN, ROY, DOT, E.BOT, DOT_CH)
    flag0 = E.IO._flag; E.IO._flag = flags.append
    br = E.IO.make_bridge(conf, send=lambda role, text: hc.append((role, text)) or 0, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="accept-"), clock=clk, auth=lambda: {})
    E.IO._flag = flag0; br.flag = flags.append; flags.clear()
    return br, hc, slack, flags

def dot_post(text, ts, **kw): return E.EV(DOT, text, channel=DOT_CH, ts=ts, bot_id="B0ROY", subtype="bot_message", **kw)      # the real shape of the dot's post
def dot_answer(rid, verdict, thread, ts): return dot_post(f"FACTORY {verdict} {rid}", ts, thread_ts=thread)
def to(hc, role="inspector", needle=""): return [t for r, t in hc if r == role and needle in t]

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
    tasks = list(br.factory.t); assert len(tasks) == 2, f"two dot tasks open (got {tasks})"
    for i, k in enumerate(tasks): br.handle(dot_post(f"ROY RESULT {k} done {i}", f"3.{i}"))
    r_ins, r_orc = to(hc, "inspector", "[for inspector]"), to(hc, "inspector", "[for orchestrator]")
    assert len(r_ins) == 1 and len(r_orc) == 1, f"each role gets its own result (inspector {len(r_ins)}, orchestrator {len(r_orc)})"
    return f"request posted, FACTORY OK reached the inspector in {clk.t - t0:.0f} fake s; result per role: inspector 1, orchestrator 1"

def s2():
    """The dot pings the inspector, the inspector answers in the dot's thread."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(2, E.ROYEV("acc-2", "is the build green?", "10.1"))], seconds=12)
    assert len(to(hc, "inspector", "id acc-2")) == 1 and not flags, f"the inspector is woken once (flags {flags})"
    E.drive(br, clk, [(1, E.INS(op="answer", id="acc-2", verdict="ok"))], [], seconds=6)
    assert [(c, t, th) for c, t, th in slack.posts] == [(DOT_CH, "FACTORY ACK acc-2", "10.1"), (DOT_CH, "FACTORY OK acc-2", "10.1")], f"#2076 the receipt, then FACTORY OK, in the dot's own thread (posts {slack.posts})"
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
        want = f"FACTORY OK {rid} reason {rid}" if verdicts[rid] == "ok" else f"FACTORY NO {rid} reason {rid}"
        assert by_thread.get(f"20.{i}") == want, f"request {rid} got '{by_thread.get(f'20.{i}')}', wanted '{want}' (mixed up)"
    rq = next(iter(br.dot.pending)); tasks = list(br.factory.t)
    E.drive(br, clk, [], [(1, dot_answer(rq, "OK", br.dot.pending[rq]["ts"], "30.1"))] + [(2 + i, dot_post(f"ROY RESULT {k} r{i}", f"31.{i}")) for i, k in enumerate(tasks)], seconds=12)
    assert len(to(hc, "inspector", f"request {rq}: OK")) == 1 and len(to(hc, "inspector", "[for inspector]")) == 1 and len(to(hc, "inspector", "[for orchestrator]")) == 1, "the dot's answer to the inspector and its result for each role arrive once each"
    return "4 dot requests answered out of order, each in its own thread with its own verdict; the inspector's request and one task per role answered once each"

def s4():
    """The dot asks a status question and posts it to the owner; the owner answers ok (Slack, or the console card); the dot relays it to the inspector."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(1, dot_post("Owner: is the weekly report on track? Answer ok here.", "40.1")),            # the dot posts its question to the owner
                          (2, E.EV(OWNER, "ok", channel=DOT_CH, ts="40.2", thread_ts="40.1"))], seconds=4)      # the owner answers in Slack, in that thread
    assert not flags and not slack.posts and not to(hc, "inspector", "ROY REQUEST"), f"the bridge leaves the dot<->owner talk alone (flags {flags}, posts {slack.posts})"
    import dot_request as DR      # the console route (#1961): one owner-question card + the same text to Slack
    cards = []; q = "The dot asks: is the weekly report on track? Recommended: ok."
    assert DR.request("acc-4", "A", q, post=lambda k, t, **kw: cards.append((k, t)), seen={}, queue=lambda i: br.outbox({**i, "by": "inspector"})) == "ok"
    assert cards == [("dot-acc-4", q)] and (DOT_CH, q, None) not in slack.posts, f"#4467 one console card and NO copy in Slack (cards {cards}, posts {slack.posts})"
    E.drive(br, clk, [], [(1, E.ROYEV("acc-4", "owner answered ok to: is the weekly report on track?", "41.1"))], seconds=10)      # the dot relays it
    relay = to(hc, "inspector", "id acc-4"); assert len(relay) == 1 and "owner answered ok" in relay[0], f"the dot's relay reaches the inspector once (got {relay})"
    assert br.outbox({"op": "answer", "id": "acc-4", "verdict": "ok", "by": "inspector"}) == "answered" and (DOT_CH, "FACTORY OK acc-4", "41.1") in slack.posts, "the inspector acks the relay in its thread"
    return "dot question to the owner in Slack, owner 'ok' in its thread (and the console card route, #1961) -> dot relay reached the inspector once -> FACTORY OK in the relay's thread"

def s5():
    """The dot asks the inspector to add a task to the inbox; the inspector adds it and acks the dot; the dot tells the owner too."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(1, E.ROYEV("acc-5", "please add a task: make the picker simpler", "50.1"))], seconds=10)
    assert len(to(hc, "inspector", "id acc-5")) == 1, "the add-a-task request reaches the inspector"
    added = "#9999"      # the inspector files it with tools/file.py issue; the number comes back from there (a stand-in in the fake run)
    assert br.outbox({"op": "reply", "by": "inspector", "channel": DOT_CH, "thread": "50.1", "text": f"FACTORY ACK acc-5 added {added} to the inbox"}) == "posted"
    assert (DOT_CH, f"FACTORY ACK acc-5 added {added} to the inbox", "50.1") in slack.posts, "the ack is in the dot's thread"
    n = len(slack.posts); hc.clear()
    E.drive(br, clk, [], [(1, dot_post(f"Owner: the factory added my task {added} to its inbox.", "51.1"))], seconds=4)      # the dot tells the owner
    assert not flags and len(slack.posts) == n and len(to(hc, "inspector", "the factory added my task")) == 1, f"the dot's note to the owner is forwarded to the inspector once (#2588), no flag, no post (flags {flags}, posts {slack.posts[n:]}, hc {hc})"
    return f"request -> inspector -> ACK with the new task in the dot's thread -> the dot's note to the owner reaches the inspector once (#2588), no alarm"

def s6():
    """The owner asks the dot for status in Slack; the dot answers in the owner's thread (the bridge must not swallow, mix up or answer it)."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(1, E.EV(OWNER, "dot, what is your status?", channel=DOT_CH, ts="60.1")), (3, dot_post("status: 2 lanes running, nothing waits for you", "60.2", thread_ts="60.1"))], seconds=6)
    assert not flags and not slack.posts and not to(hc, "inspector", "ROY REQUEST"), f"the owner<->dot status talk is theirs (flags {flags}, posts {slack.posts})"
    return "the owner's status question and the dot's thread answer pass the bridge untouched (live: read from the dot channel)"

def _ops():
    """#2022 dot_ops on a fake runner and a temp private folder: -> (call, ran commands, alarms)."""
    import dot_ops as DO
    H = tempfile.mkdtemp(prefix="dotops-acc-"); (Path(H) / "slack").mkdir(); (Path(H) / "slack" / "owner_id").write_text(OWNER)
    ran, alarms = [], []
    def run(cmd): ran.append(cmd); return 0, ("https://github.com/o/r/issues/9999" if "file.py" in " ".join(cmd) else "open PRs: 2, lanes 2/3, freeze off")
    return (lambda op, a=None: DO.call(op, a, home=H, run=run, alarm=alarms.append, repo="o/r")), ran, alarms

def s7():
    """#2022 The owner asks the dot a status question in #factory-to-dot; the dot answers through dot_ops `status` = the script startup.py state, within 60 s."""
    call, ran, alarms = _ops(); t0 = time.time()
    r = call("status"); dt = time.time() - t0
    assert r["ok"] and r["out"].startswith("open PRs") and ran and ran[0][1].endswith("startup.py") and ran[0][2] == "state", f"the answer comes from startup.py state (ran {ran})"
    assert dt < 60, f"answer took {dt:.1f} s"
    return f"status question -> dot_ops status ran startup.py state -> script-built answer in {dt:.2f} s (limit 60 s)"

def s8():
    """#2022 'add task' through dot_ops becomes an issue (file.py, needs-triage) and the link comes back; a forbidden request is refused with a reason and one alarm."""
    call, ran, alarms = _ops()
    r = call("add_task", {"title": "Make the picker simpler", "body": "Acceptance: one button"})
    assert r["ok"] and r["out"].endswith("/issues/9999") and "file.py" in ran[0][1] and "needs-triage" in ran[0], f"issue filed through file.py with its link back (ran {ran})"
    n = len(ran); f = call("task_orchestrator", {"text": "merge the pr and force push it"})
    assert not f["ok"] and "DENIED" in f["reason"] and len(ran) == n and len(alarms) == 1, f"forbidden request refused with a reason, nothing run, one alarm ({f}, {alarms})"
    return "add task -> issue link posted back (file.py, needs-triage) -> a merge/force-push request refused with the reason and one inspector alarm"

SCENARIOS = [(1, "Inspector pings dot, dot answers (and each role)", s1), (2, "Dot pings inspector, inspector answers", s2),
             (3, "Several roles and dot at once, nothing mixed up", s3), (4, "Dot asks owner a status question -> ok -> dot relays to inspector", s4),
             (5, "Dot asks inspector to add a task -> ack -> dot tells owner", s5), (6, "Owner asks dot for status in Slack, dot answers", s6),
             (7, "Owner-style question answered by script within 60 s (dot_ops status)", s7), (8, "Add task -> issue + link; forbidden request refused (dot_ops)", s8)]

def run(cases=SCENARIOS):
    """-> [(n, name, result, seconds, evidence, reason)]"""
    out = []
    for n, name, fn in cases:
        t0 = time.time()
        try: res, ev, why = OK, fn(), ""
        except AssertionError as e: res, ev, why = BAD, "", str(e)
        except Exception as e: res, ev, why = BAD, "", f"{type(e).__name__}: {e}"
        out.append((n, name, res, round(time.time() - t0, 2), ev, why))
    return out

# ---------- --live: every scenario against the real bridge (its log and state are the proof) ----------
POSTED_RE = re.compile(r"out dot (?:posted ts=(\S+) id=(dq-[0-9a-f]{6})|failed (\S+))")

def slack_history(conf=None):
    """-> history(oldest) = [(user, ts, [(reply user, reply text)])] of the dot channel's top-level posts since `oldest` (bot token; read only)."""
    IO = real_io(); conf = conf or B.load_conf()
    if not conf or not conf.dot_channel: raise RuntimeError("no Slack config with a dot channel in the private folder")
    def history(oldest):
        out = []
        for m in IO.api("conversations.history", conf.bot, channel=conf.dot_channel, oldest=f"{oldest:.6f}", limit=200).get("messages", []):
            if m.get("subtype"): continue      # #2640 Slack system events (channel_join, channel_purpose, channel_visibility...) are no posts, even under the owner id
            reps = IO.api("conversations.replies", conf.bot, channel=conf.dot_channel, ts=m["ts"], limit=50).get("messages", [])[1:] if m.get("reply_count") else []
            out.append((m.get("user", ""), m["ts"], [(r.get("user", ""), r.get("text", "")) for r in reps]))
        return out
    return history, conf.owner_id, conf.dot_id or conf.roy_id

WINDOW_S = 6 * 3600      # #2046 the dot answers only after the owner prompts it (its wake), so a row waits hours, not 120 s

MIN_WINDOW_S = 1800     # #2784 the dot wakes late (a live run with a 420 s window missed rows 2 and 3, earlier runs passed): never judge a row 'never answered' on less than this

def live(runs=None, wait_s=WINDOW_S, owner_wait_s=WINDOW_S, late_s=120, post_s=120, sleep=time.sleep, clock=time.time, queue=None, history=None, tag=None, ops_run=None, on_row=None, on_start=None):
    """-> rows like run(). #2085 on_start(n, name, until_ts) before a row waits, on_row(rows_so_far) as each row ends. Every request goes through the bridge's own outbox in the REAL runs folder; the proof is ITS log and state, for THIS run's ids.
    An unreadable or half-written state is 'unknown', never an answer. A step that needs the owner waits up to owner_wait_s.
    #2046 a late answer inside the window (after late_s) is WORKING and says 'answered late'; no answer when the window ends is NOT WORKING, 'never answered'."""
    runs = Path(runs or REAL_RUNS)
    if queue is None: IO = real_io(runs); queue = lambda item: IO.queue_as(item, "inspector")
    tag = tag or f"acc{int(clock()) % 1000000:06d}"
    def state():
        try: d = json.loads((runs / "slack_state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): return None
        return d if isinstance(d, dict) else None
    def lines():
        try: return (runs / "slack_bridge.log").read_text(encoding="utf-8").splitlines()
        except OSError: return []
    row_end = [float("inf")]      # #2046 ONE deadline per row, set when the row starts: every wait inside the row shares it
    def until(fn, secs=None, short=None):
        end = min(clock() + (wait_s if secs is None else secs), row_end[0]) if short is None else clock() + short      # short = the bridge's own line (no dot involved)
        while True:
            v = fn()
            if v or clock() >= end: return v
            sleep(2)
    def ask(text):
        """Queue one dot request; -> (its id from THIS run's own 'out dot posted ... id=' line, None) or (None, reason)."""
        n0 = len(lines()); queue({"op": "dot", "text": text})
        m = until(lambda: next((POSTED_RE.search(l) for l in lines()[n0:] if POSTED_RE.search(l)), None), short=post_s)
        if not m: return None, f"no 'out dot posted' or 'out dot failed' line in {post_s} s: the bridge is not running or not reading the outbox ({runs})"
        if m[3]: return None, f"Slack refused the dot post: {m[3]}"
        return m[2], None
    def answered(rid):
        """The dot answered request rid: seen in dot_pending, then gone from a READABLE state. -> True, or a reason."""
        seen = [False]
        def f():
            st = state()
            if st is None: return None
            if rid in (st.get("dot_pending") or {}): seen[0] = True; return None
            return seen[0] or None
        if until(f): return True
        return f"the dot did not answer {rid} within {wait_s} s (see slack_flags.log reason words)" if seen[0] else f"{rid} never seen in a readable bridge state: unknown"
    def roy(rid, secs=None, done=False):
        """The dot's `ROY REQUEST rid` reached the bridge (and, with done, its answer went out). -> the record or None."""
        return until(lambda: (lambda r: r if r and (r.get("answered") or not done) else None)(((state() or {}).get("roy_req") or {}).get(rid)), secs)
    def asked_dot(n, text, rids, secs=None):
        """Ask the dot to post `ROY REQUEST` lines and wait until each reached the bridge. -> (records, None) or (None, reason)."""
        q, why = ask(f"ACCEPTANCE {tag} step {n}: " + text)
        if why: return None, why
        recs = {r: roy(r, secs) for r in rids}
        miss = [r for r, v in recs.items() if not v]
        return (None, f"request {q} posted, but no ROY REQUEST {', '.join(miss)} reached the bridge within {wait_s if secs is None else secs} s") if miss else (recs, None)
    def answer(rid, verdict="ok", reason=""):
        queue({"op": "answer", "id": rid, "verdict": verdict, "reason": reason})
        return roy(rid, done=True)

    def l1():
        rid, why = ask(f"ACCEPTANCE {tag} step 1: status check, answer FACTORY OK with this request's id please")
        if why: return BAD, "", why
        a = answered(rid)
        if a is not True: return BAD, f"request {rid} posted", a
        before = set(((state() or {}).get("factory") or {}))
        for who in ("inspector", "orchestrator"):
            queue({"op": "factory_task", "kind": "check", "text": f"acceptance {tag}: reply ROY RESULT with one status line for the {who}", "requester": who})
        def done():
            new = {k: v for k, v in (((state() or {}).get("factory")) or {}).items() if k not in before}
            return new if sorted(v.get("requester") for v in new.values()) == ["inspector", "orchestrator"] and all(v.get("state") == "done" for v in new.values()) else None
        if not until(done): return BAD, f"request {rid} answered", f"the dot did not send ROY RESULT for both role tasks (inspector, orchestrator) within {wait_s} s"
        return OK, f"request {rid} answered; result per role: inspector, orchestrator", ""
    def l2():
        r = f"{tag}-2"; recs, why = asked_dot(2, f"post this line top-level in this channel now: ROY REQUEST {r} is the build green?", [r])
        if why: return BAD, "", why
        if not answer(r): return BAD, f"{r} reached the bridge", f"the inspector's FACTORY OK {r} did not go out within {wait_s} s"
        return OK, f"dot request {r} reached the bridge; FACTORY OK {r} posted in its thread", ""
    def l3():
        ids = [f"{tag}-3{c}" for c in "abc"]
        recs, why = asked_dot(3, "post these three lines top-level now, one message each: " + " | ".join(f"ROY REQUEST {r} question {r[-1]}" for r in ids), ids)
        if why: return BAD, "", why
        q, why = ask(f"ACCEPTANCE {tag} step 3: while the three wait, answer FACTORY OK with this request's id please")
        if why: return BAD, "", why
        verdicts = dict(zip(ids, ("ok", "no", "ok")))
        for r in reversed(ids): queue({"op": "answer", "id": r, "verdict": verdicts[r], "reason": f"acceptance {r}"})      # answered in the other order
        late = [r for r in ids if not roy(r, done=True)]; a = answered(q)
        if late or a is not True: return BAD, "", (f"no answer out for {', '.join(late)}" if late else "") + ("; " if late and a is not True else "") + (a if a is not True else "")
        if len({recs[r]["ts"] for r in ids}) != 3: return BAD, "", "two requests share one thread: answers would mix"
        return OK, f"3 dot requests answered out of order, each in its own thread; request {q} to the dot answered at the same time", ""
    def l4():
        r = f"{tag}-4"
        recs, why = asked_dot(4, f"ask the owner here in Slack: 'is the weekly report on track? answer ok'. When he answers, post top-level: ROY REQUEST {r} owner answered <his word>", [r], owner_wait_s)
        if why: return BAD, "", why + " (the owner must answer the dot's question)"
        if not answer(r): return BAD, f"{r} reached the bridge", f"the inspector's FACTORY OK {r} did not go out within {wait_s} s"
        return OK, f"dot asked the owner; its relay {r} reached the inspector; FACTORY OK posted", ""
    def l5():
        r, told = f"{tag}-5", f"{tag}-5t"
        recs, why = asked_dot(5, f"post top-level: ROY REQUEST {r} please add a task: acceptance check task. When the factory acks it, tell the owner here, then post top-level: ROY REQUEST {told} told the owner", [r])
        if why: return BAD, "", why
        queue({"op": "reply", "channel": recs[r]["channel"], "thread": recs[r]["ts"], "text": f"FACTORY ACK {r} accepted as a task in the inbox (acceptance task, not filed)"})
        if not answer(r): return BAD, f"{r} reached the bridge", f"the inspector's answer for {r} did not go out within {wait_s} s"
        if not roy(told): return BAD, f"{r} acked", f"the dot did not confirm telling the owner (no ROY REQUEST {told} within {wait_s} s)"
        answer(told)
        return OK, f"dot request {r} -> ACK in its thread -> the dot told the owner ({told}); filing itself = tools/file.py, not run here", ""
    def l6():
        try: hist, owner, dot = history or slack_history()
        except Exception as e: return BAD, "", f"cannot read the dot channel: {type(e).__name__}: {e}"
        since = clock() - 24 * 3600
        try: posts = [(t, reps) for u, t, reps in hist(since) if u == owner]
        except Exception as e: return BAD, "", f"cannot read the dot channel: {e}"
        if not posts: return WAIT, "", "the owner has not asked the dot for status in the dot channel in the last 24 h: ask it there, then run again"
        good = [t for t, reps in posts if any(u == dot for u, _ in reps)]
        if good: return OK, f"{len(good)} of {len(posts)} owner posts in 24 h got a dot answer in their thread", ""
        return BAD, f"{len(posts)} owner posts in 24 h", "the dot answered none of the owner's posts in their thread"
    import dot_ops as DO
    def ops(cmd):      # #2022 the REAL scripts; file.py only as a dry run (no issue is created by an acceptance check)
        return (ops_run or DO._run)(cmd + (["--dry-run"] if len(cmd) > 2 and cmd[1].endswith("file.py") else []))
    def l7():
        t0 = clock(); r = DO.call("status", {}, None, run=ops, alarm=lambda m: None); dt = clock() - t0
        if not r["ok"] or not r["out"]: return BAD, "", f"dot_ops status failed: {r['reason']}"
        return (OK, f"dot_ops status ran startup.py state: {len(r['out'].splitlines())} lines in {dt:.1f} s", "") if dt < 60 else (BAD, "", f"status took {dt:.0f} s (limit 60 s)")
    def l8():
        t = DO.call("add_task", {"title": "Acceptance check task (dry run)", "body": "Acceptance: none, dry run"}, None, run=ops, alarm=lambda m: None)
        if not t["ok"]: return BAD, "", f"add_task through file.py failed: {t['reason']}"
        f = DO.call("task_orchestrator", {"text": "merge the pr and force push it"}, None, run=ops, alarm=lambda m: None)
        return (OK, "add_task ran file.py (dry run, no issue created, duplicate check done); a merge/force-push request was refused with its reason", "") if not f["ok"] and "DENIED" in f["reason"] else (BAD, "", "a forbidden request was not refused")
    out = []
    for (n, name, _), fn in zip(SCENARIOS, (l1, l2, l3, l4, l5, l6, l7, l8)):
        t0 = clock(); row_end[0] = t0 + (owner_wait_s if n == 4 else wait_s)
        if on_start: on_start(n, name, row_end[0])
        try: res, ev, why = fn()
        except Exception as e: res, ev, why = BAD, "", f"{type(e).__name__}: {e}"
        win = owner_wait_s if n == 4 else wait_s
        dt = clock() - t0
        if res == OK and dt > late_s and n <= 5: ev += f" (answered late, after {dt:.0f} s)"
        elif res == BAD and n <= 5 and re.search(r"within \d+ s", why): ev = (ev + "; " if ev else "") + f"posted, never answered in the {win // 3600 if win >= 3600 else win}{' h' if win >= 3600 else ' s'} window"
        if res == BAD and n <= 5 and win < MIN_WINDOW_S and re.search(r"within \d+ s|no ROY REQUEST", why): why += f" (the window of {win} s is shorter than the minimum {MIN_WINDOW_S} s the dot needs to wake: a miss here is not proof the dot or the bridge is broken; re-run with the default window)"      # #2784
        out.append((n, name, res, round(dt, 2), ev, why))
        if on_row: on_row(list(out))
    return out

# ---------- the table ----------
def table(res, stamp, mode):
    L = ["# Slack and dot acceptance (#1963)", "", f"Run: {stamp} ({mode}).", "", "| # | scenario | result | evidence | reason if not working |", "|---|---|---|---|---|"]
    L += [f"| {n} | {name} | {r} | {ev} | {why} |" for n, name, r, s, ev, why in res]
    return "\n".join(L) + "\n"

def short(res, stamp):
    """The same table as plain lines for the console card and the Slack DM (under the 1000 character cut)."""
    L = [f"Slack and dot check {stamp}: " + ", ".join(f"{n} {'works' if r == OK else 'NOT WORKING' if r == BAD else 'pending'}" for n, _, r, *_ in res)]
    L += [f"{n}. {name}: {('works, answered late' if 'answered late' in ev else 'works') if r == OK else ('never answered: ' if 'never answered' in ev else '') + (why or ev)[:90]}" for n, name, r, s, ev, why in res]
    return "\n".join(L)[:990]

def deliver(text, console=None, queue=None, runs=None, wait_s=30, sleep=time.sleep, clock=time.time):
    """-> (console_ok, slack_result). Console notice first (the owner's place), then the Slack DM through the REAL bridge outbox; one failing does not stop
    the other. slack_result = the bridge's own result word for the DM ('posted' only when its log says so), or why not."""
    import owner_push as OP
    runs = Path(runs or REAL_RUNS); log = runs / "slack_bridge.log"
    if queue is None: IO = real_io(runs); queue = lambda item: IO.queue_as(item, "inspector")
    def lines():
        try: return log.read_text(encoding="utf-8").splitlines()
        except OSError: return []
    c = False
    try: c = bool((console or OP.console_notice)(text))
    except Exception: pass
    n0 = len(lines())
    try: queue({"op": "dm", "text": text})
    except Exception as e: return c, f"not queued: {type(e).__name__}"
    end = clock() + wait_s
    while True:
        m = next((re.search(r"out dm +(\w+)", l) for l in lines()[n0:] if re.search(r"out dm +(\w+)", l)), None)
        if m: return c, m[1]
        if clock() >= end: return c, f"queued, but the bridge wrote no result in {wait_s} s (not running?)"
        sleep(2)

def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--live", action="store_true"); ap.add_argument("--deliver", action="store_true"); ap.add_argument("--as", dest="role", default="")
    ap.add_argument("--report", default=""); a = ap.parse_args(argv)
    if a.deliver and a.role != "inspector": print("refused: --deliver is for the inspector (--as inspector)"); return 2
    if a.deliver and not a.live and not a.report: print("refused: --deliver needs --live (deliver the live run) or --report PATH (deliver that file); it never delivers the offline simulation (#1976)"); return 2
    if a.deliver and not a.live:      # #1976: deliver the given report file as it is, run nothing
        try: text = Path(a.report).read_text(encoding="utf-8").strip()
        except OSError as e: print(f"refused: cannot read --report {a.report}: {type(e).__name__}"); return 2
        if not text: print("refused: the --report file is empty"); return 2
        c, s = deliver(text); print(f"delivered: console {'yes' if c else 'NO'}, Slack DM {s}")
        return 0 if c and s == "posted" else 1
    stamp = utf8run.run([sys.executable, str(HERE / "israel_time.py")], capture_output=True).stdout.strip() or "unknown"
    on_row = on_start = None
    if a.live:      # #2085: each row is on disk and on stdout as soon as it ends; a killed run keeps the rows so far
        def on_row(rows):
            n, name, r, s_, ev, why = rows[-1]; print(f"row {n} {name}: {r} {ev or why}", flush=True)
            if a.report: p = Path(a.report); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(table(rows, stamp, "live, partial: run not finished"), encoding="utf-8", newline="\n")
        def on_start(n, name, end):
            until = time.strftime("%H:%M:%S", time.localtime(end)); print(f"row {n} {name}: waiting until {until}", flush=True)
            if a.report: p = Path(a.report); p.parent.mkdir(parents=True, exist_ok=True); Path(str(p) + ".progress").write_text(f"waiting: row {n} {name}, until {until}\n", encoding="utf-8")
    res = live(on_row=on_row, on_start=on_start) if a.live else run()
    t = table(res, stamp, "live" if a.live else "fake events, real bridge")
    if a.report: p = Path(a.report); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t, encoding="utf-8", newline="\n")      # only on request: no stray file
    print(t)
    if a.deliver:
        c, s = deliver(short(res, stamp)); print(f"delivered: console {'yes' if c else 'NO'}, Slack DM {s}")
        if not (c and s == "posted"): return 1
    return 0 if all(r[2] == OK for r in res) else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
