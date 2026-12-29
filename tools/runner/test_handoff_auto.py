# Tests for the automatic control-session refresh (#924), fake hc, fake clock, fixture transcripts: python tools/runner/test_handoff_auto.py
import re, os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import calendar, itertools, json, sys, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handoff as H, recover as RC

NOW = 1_800_000_000.0
SEQ = itertools.count()      # unique state-file names: id(e) is reused after GC, so a new env could read an old test's file (flaky "the gap comes from config")
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def asst(inp=1, cc=0, cr=0, side=False, t=NOW - 3600):
    return json.dumps({"type": "assistant", "isSidechain": side, "timestamp": iso(t), "message": {"usage": {"input_tokens": inp, "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr, "output_tokens": 9}}})
def user(text, t, meta=False, tool=False):
    c = [{"type": "tool_result", "content": "x"}] if tool else text
    return json.dumps({"type": "user", "isMeta": meta, "timestamp": iso(t), "message": {"content": c}})
def write(p, lines): p.parent.mkdir(parents=True, exist_ok=True); p.write_text("\n".join(lines) + "\n", encoding="utf-8")

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    # ---- context_tokens
    f = t / "a.jsonl"
    write(f, [asst(1, 2, 3), asst(100, 0, 0, side=True)])
    assert H.context_tokens(f) == 6, "sum of the newest main-chain line; the sidechain line is ignored"
    write(f, [asst(10, 20, 300000), json.dumps({"type": "system", "subtype": "compact_boundary", "compactMetadata": {"preTokens": 507000}}), asst(5, 6, 7)])
    assert H.context_tokens(f) == 18, "after a compaction the small number"
    write(f, [asst(1, 1, 1), "{broken json", asst(2, 2, 2) + "x"])
    assert H.context_tokens(f) == 3, "broken lines skipped"
    assert H.context_tokens(t / "nope.jsonl") is None
    sub = t / "s" / "subagents" / "x.jsonl"; write(sub, [asst(9)])
    assert H.context_tokens(sub) is None, "a subagent transcript is not the main chain"
    write(f, [asst(1)] + [user("x" * 1000, NOW)] * 400 + [asst(4)])
    assert H.context_tokens(f) == 4, "reads only the tail of a big file"
    # ---- owner_last
    write(f, [user("hello", NOW - 7200), user("<hc from=inspector> x", NOW - 60), user("", NOW - 30, tool=True), user("meta", NOW - 20, meta=True)])
    assert abs(H.owner_last(f) - (NOW - 7200)) < 1, "hc, tool results and meta lines are not the owner"
    write(f, [asst(1)]); assert H.owner_last(f) is None

    # ---- refresh_due: every condition alone blocks
    ok = dict(tokens=400000, threshold=300000, status="done", status_ms=300000, idle_s=180, screen_still_s=200, owner_age_min=30, quiet_min=20)
    assert H.refresh_due(**ok) == ""
    for k, v in dict(tokens=1000, status="working", status_ms=1000, screen_still_s=10, owner_age_min=5, busy="busy", locked=True,
                     last_refresh_age_h=1, retry_in_s=60, disabled=True).items():
        assert H.refresh_due(**{**ok, k: v}), f"{k} must block"

    # ---- tick
    root = t / "proj"; runs = t / "runs"; runs.mkdir()
    cwd = {r: f"/w/{r}" for r in RC.CONTROL}
    # note: tokens=400000 is also over the default hard size (250k, #1262); Env turns that off with handoff_hard_tokens: 0
    def setup(tokens=400000, owner_min_ago=60, roles=("inspector",)):
        sess = {}
        for r in roles:
            sess[r] = {"session": f"s-{r}", "cwd": cwd[r], "started": 1}
            write(H.transcript_path(root, cwd[r], f"s-{r}"), [user("go", NOW - owner_min_ago * 60), asst(tokens)])
        return sess
    class Env:
        def __init__(self, sess, state="done", ms=400000, screen="same", busy="", frozen=False, locked=False, rc=0, roles=("inspector",)):
            self.__dict__.update(locals()); self.told, self.logs, self.refreshed, self.mem, self.sent, self.alarms = [], [], [], {}, [], []; self.cfg = {"handoff_hard_tokens": 0}   # hard size off unless a test turns it on (#1262)
            self.sf = runs / "handoff.json"
        def d(self, now):
            return dict(roles=list(RC.CONTROL), live={r: "addr-" + r for r in self.roles}, cfg=self.cfg, now=now, sessions=self.sess, root=root, cwd=lambda r: cwd[r],
                        known={}, classify=lambda p, k: "other", get=lambda a: {"status": {"state": self.state}, "status_ms": now * 1000 - self.ms}, read=lambda a: self.screen,
                        busy=lambda *a: self.busy, frozen=self.frozen, locked=self.locked, refresh=self.refresh, tell=lambda to, x: self.told.append((to, x)),
                        log=self.logs.append, state_file=self.sf, mem=self.mem, **({"orch_alarm": self.orch_alarm} if getattr(self, "orch_alarm", None) else {}),
                        send=lambda addr, text: self.sent.append((addr, text)), alarm=lambda role, text: self.alarms.append((role, text)))
        def refresh(self, role, force=False, **kw): self.refreshed.append(role); return self.rc, f"refresh {role}"
        def run(self, now): return H.tick(self.d(now))
    def due_env(**k):
        sess = setup(roles=k.get("roles", ("inspector",)))
        e = Env(sess, **k); e.run(NOW - 400)    # first tick: records the screen hash
        return e
    e = due_env(); e.run(NOW); assert e.refreshed == ["inspector"], "long + idle + quiet -> exactly one refresh"
    assert any("refreshed inspector at 400k tokens" in l for l in e.logs)
    e = Env(setup()); e.run(NOW); assert not e.refreshed, "screen not seen unchanged for 180 s yet"
    e = due_env(); e.sess = setup(owner_min_ago=5); e.run(NOW); assert not e.refreshed, "owner message 5 min ago"
    e = due_env(); e.screen = "typing"; e.run(NOW); assert not e.refreshed, "screen changed"
    e = due_env(state="working"); e.run(NOW); assert not e.refreshed, "status working"
    e = due_env(busy="executor has a running task in its queue", roles=("executor",)); e.sess = setup(roles=("executor",)); e.run(NOW); assert not e.refreshed, "running row"
    e = due_env()
    e.sess["inspector"]["session"] = "with-subagent"
    transcript = H.transcript_path(root, cwd["inspector"], "with-subagent")
    write(transcript, [user("go", NOW - 3600), asst(400000)])
    sub = transcript.with_suffix("") / "subagents" / "a.jsonl"
    write(sub, [asst(1)])
    os.utime(sub, (NOW - 120, NOW - 120))
    e.run(NOW); assert not e.refreshed, "subagent transcript changed 2 min ago"
    os.utime(sub, (NOW - 600, NOW - 600))
    e.run(NOW + 1); assert e.refreshed == ["inspector"], "a stale subagent transcript allows a refresh"
    e = due_env(); e.sf.write_text(json.dumps({"inspector": NOW - 3600}), encoding="utf-8"); e.run(NOW); assert not e.refreshed, "refreshed 1 h ago"
    # #1513: a per-role gap (config handoff_every_h_role): refreshed 2 h ago -> due for that role at 1.5 h, other roles still wait for the 4 h default
    e = due_env(); e.sf.write_text(json.dumps({"inspector": NOW - 7200}), encoding="utf-8"); e.cfg["handoff_every_h_role"] = {"orchestrator": 1.5}; e.run(NOW)
    assert not e.refreshed, "other roles unchanged: 2 h < 4 h"
    e.cfg["handoff_every_h_role"] = {"inspector": 1.5}; e.run(NOW + 1); assert e.refreshed == ["inspector"], "per-role gap 1.5 h: refreshed after 2 h"
    e = due_env(); e.sf.write_text("{}", encoding="utf-8"); e.frozen = True; e.run(NOW); assert e.refreshed == ["inspector"], "#1279: frozen does not block the refresh"
    e = due_env(); e.sf.write_text("{}", encoding="utf-8"); e.locked = True; e.run(NOW); assert not e.refreshed, "recover lock blocks"
    e = due_env(ms=60000); e.sf.write_text("{}", encoding="utf-8"); e.run(NOW); assert not e.refreshed, "#1279: status changed 60 s ago (epoch -> age) blocks"
    e = due_env(roles=("orchestrator", "inbox")); e.sess = setup(roles=("orchestrator", "inbox")); e.run(NOW - 400); e.run(NOW)
    assert e.refreshed == ["orchestrator"], "two roles due -> one per tick"
    e.sf.write_text("{}", encoding="utf-8"); e.run(NOW + 1); assert e.refreshed == ["orchestrator", "inbox"] or e.refreshed == ["orchestrator", "orchestrator"]
    e = due_env(); e.run(NOW); e2 = Env(setup(tokens=1000)); e2.run(NOW); assert not e2.refreshed, "short context"
    # ---- #1213: a busy session that never goes quiet: the log names the blocker; over the limit 30+ min = refresh at the next turn end
    e = Env(setup(owner_min_ago=5)); e.run(NOW - 3000)
    assert any("not refreshed: screen changed lately" in l and "inspector" in l for l in e.logs), "the blocking reason is logged per role"
    n = len(e.logs); e.run(NOW - 2990); assert len(e.logs) == n, "the same reason is logged once"
    e = Env(setup(owner_min_ago=25), ms=60000); e.run(NOW - 3000)
    for i in range(0, 1700, 60): e.screen = f"redraw {i}"; e.run(NOW - 2900 + i)
    assert not e.refreshed, "over the limit < 30 min: still waits for a still screen + owner quiet"
    for i in range(0, 1500, 60): e.screen = f"redraw {i}"; e.run(NOW - 1200 + i)
    assert e.refreshed and set(e.refreshed) == {"inspector"}, "over the limit 30+ min: refreshed although the screen keeps redrawing"
    e = Env(setup(owner_min_ago=25), state="working"); e.run(NOW - 3000)
    for i in range(0, 2600, 60): e.screen = f"r{i}"; e.run(NOW - 2900 + i)
    assert not e.refreshed, "never mid-turn, however long over the limit"
    e = Env(setup(owner_min_ago=25), busy="a background task is running"); e.run(NOW - 3000)
    for i in range(0, 2600, 60): e.screen = f"r{i}"; e.run(NOW - 2900 + i)
    assert e.refreshed and set(e.refreshed) == {"inspector"}, "#1262: over the limit 30+ min is refreshed at the turn end although the busy guess says busy (status is done)"
    e = Env(setup(owner_min_ago=25), busy="a background task is running"); e.cfg["handoff_overdue_force"] = False; e.run(NOW - 3000)
    for i in range(0, 2600, 60): e.screen = f"r{i}"; e.run(NOW - 2900 + i)
    assert not e.refreshed, "#1262 switch handoff_overdue_force=false: a busy session is not refreshed (old behaviour)"
    # #1262: a hard upper size forces the refresh at once (not 30 min), busy or owner chat aside; never mid-turn; the refresh saves the handoff (refresh() = recover refresh)
    def hard_env(**k):
        sess = {"inspector": {"session": "s-inspector", "cwd": cwd["inspector"], "started": 1}}
        write(H.transcript_path(root, cwd["inspector"], "s-inspector"), [user("go", NOW - 900), asst(300000)])
        e = Env(sess, **k); e.cfg = {}; e.sf = runs / "h1262.json"; return e   # default hard size 250k, own state file
    e = hard_env(busy="a background task is running", ms=60000); e.run(NOW); assert e.refreshed == ["inspector"], "hard size: forced although busy, owner chat 15 min ago, status only 60 s"
    e = hard_env(state="working"); e.run(NOW); assert not e.refreshed, "hard size: never mid-turn"
    e = hard_env(busy="a background task is running", rc=3); e.sf = runs / "h1262b.json"; e.run(NOW); assert e.refreshed == ["inspector"] and any("failed" in l for l in e.logs), "hard size: handoff not saved -> nothing killed, failure logged, backoff"
    e.refreshed.clear(); e.run(NOW + 60); assert not e.refreshed, "after a failed save: backoff, no loop"
    # #3350: two failed saves no longer switch the auto refresh off (it was the cause of 244k sessions staying for hours): backoff only, ONE named alarm at the 3rd failure
    e = hard_env(rc=3); e.sf = runs / "h2831.json"; e.run(NOW); e.run(NOW + 3700)
    assert e.refreshed == ["inspector", "inspector"] and not e.told, "two failures: no off-alarm yet (3 needed), not switched off"
    e.run(NOW + 3700 + 7300)
    assert len(e.refreshed) == 3 and any(to == "orchestrator" and "auto refresh of inspector failed 3 times" in t and "refresh inspector" in t for to, t in e.told) and not any(to == "inspector" for to, _ in e.told), "3rd failure: ONE alarm naming the last reason"
    # #3356: through alerts.py: the orchestrator unreachable (its send fails) -> the inspector gets the alarm (also when the orchestrator is the role that cannot be refreshed)
    import alerts as AL
    for role in ("inspector", "orchestrator"):
        got = []; e2 = hard_env(rc=3, roles=(role,)); e2.sess = {role: {"session": "s-" + role, "cwd": cwd[role], "started": 1}}; write(H.transcript_path(root, cwd[role], "s-" + role), [user("go", NOW - 900), asst(300000)]); e2.sf = runs / f"h3356-{role}.json"
        e2.orch_alarm = lambda r, t: AL.raise_alarm("HANDOFF", r, t, tell=lambda x: 1, inspector=got.append, push=lambda *a, **k: None, orch_state="live", health={}, inspector_state="live", digest_h=0, path=runs / f"al-{role}.json")
        e2.run(NOW); e2.run(NOW + 3700); e2.run(NOW + 3700 + 7300)
        assert len(got) == 1 and f"auto refresh of {role} failed 3 times" in got[0] and not e2.told, (role, got, e2.told, e2.refreshed, e2.logs[-3:])
    e.refreshed.clear(); e.run(NOW + 3700 + 7300 + 60); assert not e.refreshed, "still in backoff (no loop)"
    e.run(NOW + 3700 + 7300 + 3 * 7200); assert e.refreshed == ["inspector"], "tried again after the backoff"
    e = hard_env(rc=3); e.sf = runs / "h2831b.json"; e.cfg = {"handoff_hard_tokens": 0}; e.run(NOW - 400)
    for dt in (0, 3700, 12000, 20000): e.run(NOW + dt)
    e.refreshed.clear(); e.run(NOW + 40000)
    assert e.refreshed == ["inspector"] and not any("auto refresh off" in l for l in e.logs), "#3350: below the hard size it keeps retrying too"

    # ---- #1383: over the HARD size the refresh is not held by handoff_every_h (only a short gap from config), a busy role gets ONE HANDOFF NOW and is refreshed at the next turn end, one alarm if it still cannot be refreshed
    def h1383(**k):
        e = hard_env(**k); e.sf = runs / f"h1383-{len(os.listdir(runs))}.json"; return e
    e = h1383(); e.sf.write_text(json.dumps({"inspector": NOW - 3600}), encoding="utf-8"); e.run(NOW)
    assert e.refreshed == ["inspector"], "hard size: refreshed although the last refresh was 1 h ago (< handoff_every_h)"
    e = h1383(); e.sf.write_text(json.dumps({"inspector": NOW - 300}), encoding="utf-8"); e.run(NOW)
    assert not e.refreshed and any("refreshed lately" in l for l in e.logs), "hard size: a short minimum gap (config) still stops a refresh loop"
    e.cfg["handoff_hard_min_gap_min"] = 3; e.run(NOW + 1); assert e.refreshed == ["inspector"], "the gap comes from config"
    # under the hard size nothing changes: 200k is over the limit but not hard -> still held by handoff_every_h, no HANDOFF NOW sent
    e = h1383(); write(H.transcript_path(root, cwd["inspector"], "s-inspector"), [user("go", NOW - 900), asst(200000)])
    e.sf.write_text(json.dumps({"inspector": NOW - 3600}), encoding="utf-8"); e.state = "working"; e.run(NOW); e.state = "done"; e.run(NOW + 1)
    assert not e.refreshed and not any(x[1].startswith("HANDOFF NOW") for x in e.sent), "under the hard size: every_h still holds, no HANDOFF NOW"
    assert len(e.sent) == 1 and e.sent[0][1].startswith("Context notice: 200k"), "#2098: ONE notice line between the limit and the hard cap"
    # busy (turn running) over the hard size: ONE HANDOFF NOW, no refresh mid-turn, refreshed at the turn end
    e = h1383(state="working"); e.run(NOW); e.run(NOW + 60)
    assert not e.refreshed, "#2098: not before the handoff wait (120 s) is over"
    assert len(e.sent) == 1 and e.sent[0][0] == "inspector" and e.sent[0][1].startswith("HANDOFF NOW") and "save inspector" in e.sent[0][1], e.sent
    e.run(NOW + 130)
    assert e.refreshed == ["inspector"] and len(e.sent) == 1, "#2098: busy over the hard cap, owner chat 15 min ago: restarted mid-turn after the wait, still one HANDOFF NOW"
    e = h1383(state="working"); e.cfg["handoff_never_idle"] = False; e.run(NOW); e.run(NOW + 130); assert not e.refreshed, "switch off: never mid-turn"
    e.state = "done"; e.run(NOW + 400)
    assert e.refreshed == ["inspector"] and len(e.sent) == 1, "refreshed at the next safe point (turn end), still one HANDOFF NOW"
    e.refreshed.clear(); e.state = "working"; e.sf.write_text(json.dumps({}), encoding="utf-8"); e.run(NOW + 800)
    assert len(e.sent) == 2, "a later episode gets its own HANDOFF NOW (the first was cleared by the refresh)"
    # an idle role is not sent HANDOFF NOW: refresh() does the saving itself
    e = h1383(); e.run(NOW); assert e.refreshed == ["inspector"] and not e.sent
    # a blocked role (open menu/permission dialog) or an unknown state never gets HANDOFF NOW (Enter could answer the dialog), but the alarm still follows
    for stv, reason in (("blocked", "status blocked"), (None, "not refreshed: status")):
        e = h1383(state=stv)
        for i in range(5): e.run(NOW + i * 60)
        assert not any(x[1].startswith("HANDOFF NOW") for x in e.sent) and not e.refreshed, (stv, e.sent)
        e.run(NOW + 46 * 60); assert not e.sent and len(e.alarms) == 1 and e.alarms[0][0] == "inspector" and reason in e.alarms[0][1], (stv, e.alarms)
    # no refresh after the time from config: ONE alarm, naming the role and the reason
    e = h1383(state="working"); e.cfg["handoff_never_idle"] = False
    e.run(NOW); e.run(NOW + 44 * 60); assert not e.alarms, "before handoff_hard_alarm_min (45): quiet"
    e.run(NOW + 46 * 60); assert len(e.alarms) == 1 and e.alarms[0][0] == "inspector" and "status working" in e.alarms[0][1] and "250k" in e.alarms[0][1], e.alarms
    e.run(NOW + 120 * 60); e.run(NOW + 600 * 60); assert len(e.alarms) == 1, "one alarm, not repeated"
    e = h1383(state="working"); e.cfg["handoff_never_idle"] = False; e.cfg["handoff_hard_alarm_min"] = 5; e.run(NOW); e.run(NOW + 6 * 60); assert len(e.alarms) == 1, "the time comes from config"
    e = h1383(rc=3, busy="x")           # a failing save also ends in the alarm (reason: backoff / failures)
    e.run(NOW); e.run(NOW + 50 * 60); assert len(e.alarms) == 1 and "backoff after a failed handoff" in e.alarms[0][1], e.alarms
    e = h1383(state="working"); e.cfg["handoff_never_idle"] = False; e.run(NOW); e.state = "done"; e.run(NOW + 60); e.state = "working"; e.run(NOW + 46 * 60)
    assert not e.alarms, "refreshed in time: no alarm"
    # ---- #3350: no owner push for context size (any role); the refresh follows after the screen deferral
    def owner_env(role):
        e = Env(setup(owner_min_ago=25, roles=(role,)), ms=60000, roles=(role,)); e.tgs = []; e.sf = runs / f"own-{role}.json"
        orig = e.d
        e.d = lambda now: {**orig(now), "tg": lambda text: e.tgs.append(text) or 7}
        e.run(NOW - 3000)
        for i in range(0, 1500, 60): e.screen = f"redraw {i}"; e.run(NOW - 1200 + i)
        return e
    for r in ("inspector", "inbox", "executor"):
        e = owner_env(r); assert not e.tgs and set(e.refreshed) == {r}, f"{r}: refreshed, the owner is not told"
    al, lg = [], []
    # #3374: CONTEXT-OVER had no recorded action (only quiet closes): the line goes to the handoff log, nobody is told
    assert H.over_alarm("inspector", "inspector context over 70k for 31 min", lambda text: al.append(text) or 1, lg.append) == 0 and al == [] and lg == ["handoff: CONTEXT-OVER inspector (not sent, #3374): inspector context over 70k for 31 min"], (al, lg)

    e = Env(setup())
    d = e.d(NOW); d["cfg"] = {"handoff_auto": False}; assert H.tick(d) == "" and not e.refreshed, "handoff_auto=false"

    # ---- failures: backoff 1 h, 2 h, alarm after 2, off until a manual refresh works
    e = due_env(rc=3); e.run(NOW); assert e.refreshed == ["inspector"] and not e.told
    e.run(NOW + 1800); assert len(e.refreshed) == 1, "backoff 1 h"
    e.run(NOW + 3700); assert len(e.refreshed) == 2, "retry after 1 h"
    e.run(NOW + 3700 + 7300); assert len([x for x in e.told if "HANDOFF ALARM" in x[1]]) == 1 and e.told[-1][0] == "orchestrator", "alarm after 3 failures (the orchestrator for the inspector)"
    n = len(e.refreshed); e.run(NOW + 3700 + 7300 + 3 * 3600 * 10); assert len(e.refreshed) == n + 1, "#3350: never off, it keeps retrying"
    e.rc = 0; e.run(NOW + 3700 + 7300 + 6 * 3600 * 10); assert e.refreshed[-1] == "inspector" and not json.loads(e.sf.read_text())["_auto"]["inspector"].get("fails"), "success clears the failures"
    # success: the state keeps the role time written by refresh()
    e = due_env(roles=("orchestrator",)); e.sess = setup(roles=("orchestrator",)); e.run(NOW - 400); e.run(NOW)
    assert e.refreshed == ["orchestrator"]

    # ---- find_transcript: hand-started session
    hand = t / "hand"; hp = H.transcript_path(hand, "/w/x", "old"); write(hp, [user(RC.EXECUTOR_PROMPT, NOW - 100), asst(1)])
    import usage_entities as UE
    known = {"executor": RC.EXECUTOR_PROMPT, "inbox": RC.INBOX_PROMPT}
    os.utime(hp, (NOW - 100, NOW - 100))
    assert H.find_transcript("executor", {}, hand, "/w/x", NOW, known, UE.classify) == hp
    assert H.find_transcript("inbox", {}, hand, "/w/x", NOW, known, UE.classify) is None, "first prompt is another role"
    assert H.find_transcript("executor", {}, hand, "/w/x", NOW + 1000, known, UE.classify) is None, "not changed in the last 10 min"

    # ---- --session-id in the argv, control_sessions.json written
    for r in RC.CONTROL:
        cw, argv = RC.control_argv(r, "/mc", "/pd", session_id="uuid-1")
        assert argv[argv.index("--session-id") + 1] == "uuid-1" and RC.RC_PREFIX + r in argv[argv.index("--remote-control") + 1] and argv[-1].startswith(RC.HANDOFF_LINE.split("{")[0])
    assert "--session-id" not in RC.control_argv("inbox", "/mc", "/pd")[1]
    RC.record_session(runs, "inbox", "uuid-1", "/mc", now=5)
    assert json.loads((runs / "control_sessions.json").read_text())["inbox"] == {"session": "uuid-1", "cwd": "/mc", "started": 5, "history": ["uuid-1"]}
    RC.record_session(runs, "inbox", "uuid-2", "/mc", now=6)
    assert json.loads((runs / "control_sessions.json").read_text())["inbox"]["history"] == ["uuid-1", "uuid-2"], "#955: old sessions are kept"
    assert H.slug(r"C:\work\Oren_study\a") == "C--work-Oren-study-a"

    # ---- #1087: a usage alarm on a control role requests the same refresh (no token threshold; owner quiet 2 min is enough)
    import usage_entities as UE2
    rows = [{"entity": "inspector", "day_pct": 12.0, "week_pct": 1.0, "issue": None}, {"entity": "orchestrator", "day_pct": 5.0, "week_pct": 1.0, "issue": None},
            {"entity": "governor", "day_pct": 9.0, "week_pct": 1.0, "issue": None}]
    assert UE2.control_over_limit(rows) == ["inspector"], "control role over its share (governor and roles under the limit are not refreshed)"
    sfr = runs / "req.json"
    H.request_refresh(sfr, "inspector", NOW - 300); H.request_refresh(sfr, "inspector", NOW - 200)
    assert json.loads(sfr.read_text())["_req"]["inspector"] == NOW - 300, "a pending request is kept, not renewed"
    def req_env(tokens=130000, owner_min_ago=3, request=True, **k):
        sess = setup(tokens=tokens, owner_min_ago=owner_min_ago)
        e = Env(sess, **k); e.sf = runs / f"h-{next(SEQ)}.json"
        if request: H.request_refresh(e.sf, "inspector", NOW - 500)
        e.run(NOW - 400); return e
    e = req_env(); e.run(NOW); assert e.refreshed == ["inspector"], "alarm -> request -> refresh although the context is below the 150k limit and the owner wrote 3 min ago"
    assert "_req" not in json.loads(e.sf.read_text()) or "inspector" not in json.loads(e.sf.read_text()).get("_req", {}), "request cleared after the refresh"
    e.run(NOW + 10); assert e.refreshed == ["inspector"], "no double refresh"
    e = req_env(request=False); e.run(NOW); assert not e.refreshed, "no request, short context: nothing"
    e = req_env(owner_min_ago=1); e.run(NOW); assert not e.refreshed, "owner wrote 1 min ago: wait for the gap"
    e = req_env(state="working"); e.run(NOW); assert not e.refreshed, "not idle: wait"
    e = req_env(rc=3); e.run(NOW); assert e.refreshed == ["inspector"] and json.loads(e.sf.read_text())["_req"]["inspector"], "no handoff saved: nothing killed, request stays for the retry"
    e.run(NOW + 60); assert len(e.refreshed) == 1, "backoff after a failed handoff"
    e = req_env(); e.sf.write_text(json.dumps({"inspector": NOW - 100, "_req": {"inspector": NOW - 500}})); e.run(NOW)
    assert not e.refreshed, "a request older than the last refresh is stale"
    # ---- #1482: a usage alarm never refreshes a session smaller than handoff_request_min_tokens (120k); it counts once the context has grown
    e = req_env(tokens=100000); e.run(NOW); assert not e.refreshed, "alarm on a 100k session: no refresh"
    assert json.loads(e.sf.read_text())["_req"]["inspector"], "the request stays for later"
    e = req_env(tokens=1000); e.run(NOW); assert not e.refreshed, "alarm on a tiny session: no refresh"
    # ---- #1087: the inspector's cwd is the parent folder: every command in the messages is an absolute path
    cwd_i, argv_i = RC.control_argv("inspector", "/work/repo", "/pd", session_id="u")
    assert cwd_i == "/work" and "/work/repo/tools/runner/handoff.py" in argv_i[-1] and "restarted" in argv_i[-1], "fresh prompt: absolute handoff path + say you restarted"
    for r in RC.CONTROL:
        assert "restarted" in RC.control_argv(r, "/work/repo", "/pd")[1][-1]
    msgs = []
    d = dict(hc=lambda *a: (msgs.append(a), (0, ""))[1], find=lambda r: {"address": "a", "status": "done"}, start=lambda r: 0, live_file=t / "nolive.md", queue="", patterns=None,
             wait_min=0.01, now=time.time, sleep=lambda s: None, tell=lambda *a: None, log=lambda m: None, state_file=t / "x.json", handoff_py="/work/repo/tools/runner/handoff.py", state_dir="/work/repo/tools/runner/.runs/roles")
    RC.refresh("inspector", d)
    sent = [a[2] for a in msgs if a[0] == "send"][0]
    assert "/work/repo/tools/runner/handoff.py save inspector" in sent and "/work/repo/tools/runner/.runs/roles/inspector-state.md" in sent, "HANDOFF NOW works from any folder"
    # ---- #1213: the limit is 150k (config.toml), the watchdog checks every tick, a red alarm after 30 min, the numbers are written for the status line + dashboard
    import tomllib
    assert tomllib.loads((Path(H.__file__).parent / "config.toml").read_text(encoding="utf-8"))["handoff_context_tokens"] == 150000
    # ---- #1758: the orchestrator, inspector and executor refresh at ~100k (config.toml, one place); inbox keeps 150k
    _cfg = tomllib.loads((Path(H.__file__).parent / "config.toml").read_text(encoding="utf-8"))
    assert _cfg["handoff_context_tokens_role"] == {r: 90000 for r in ("orchestrator", "inspector", "executor", "inbox")}  # #4353, #4839: 90k
    assert H.role_limit(_cfg, "orchestrator") == 90000 and H.role_limit(_cfg, "inbox") == 90000 and H.role_limit({}, "orchestrator") == 150000
    def env13(tokens, roles=("inbox",), **k):
        e = Env(setup(tokens=tokens, roles=roles), roles=roles, **k); e.alarms = []; e.sf = runs / f"h13-{next(SEQ)}.json"; return e
    def run13(e, now, cfg=None):
        dd = e.d(now); dd["cfg"] = cfg or {}; dd["alarm"] = lambda role, text: e.alarms.append((role, text)); return H.tick(dd)
    for tk, want in ((149_999, []), (150_000, ["inbox"]), (160_000, ["inbox"])):
        e = env13(tk); run13(e, NOW - 400); run13(e, NOW); assert e.refreshed == want, (tk, e.refreshed)
    for role, tk, want in (("orchestrator", 89_999, []), ("orchestrator", 90_000, ["orchestrator"]), ("inspector", 90_000, ["inspector"]), ("inbox", 89_999, []), ("inbox", 90_000, ["inbox"])):  # #4353, #4839: 90k
        e = env13(tk, roles=(role,)); run13(e, NOW - 400, _cfg); run13(e, NOW, _cfg); assert e.refreshed == want, (role, tk, e.refreshed)
    e = env13(160_000); run13(e, NOW, {"handoff_auto": False}); assert not e.refreshed and not e.sf.exists(), "the switch turns it all off"
    # numbers for the status line / dashboard
    e = env13(120_000); run13(e, NOW); st = json.loads(e.sf.read_text()); assert st["_ctx"] == {"inbox": 120_000} and st["_ctx_limit"] == 150_000
    # over the limit but never idle (busy): refresh never happens; after 30 min a red alarm, then at most hourly; a refresh that works clears it
    e = env13(160_000, busy="subagent running")
    run13(e, NOW); assert not e.refreshed and not e.alarms
    run13(e, NOW + 29 * 60); assert not e.alarms, "29 min is not yet"
    run13(e, NOW + 31 * 60); assert len(e.alarms) == 1 and e.alarms[0][0] == "inbox" and "over 150k" in e.alarms[0][1], e.alarms
    run13(e, NOW + 60 * 60); assert len(e.alarms) == 1, "not again within the hour"
    run13(e, NOW + 95 * 60); assert len(e.alarms) == 2
    e.sess = setup(tokens=1000, roles=("inbox",)); run13(e, NOW + 100 * 60); run13(e, NOW + 200 * 60); assert len(e.alarms) == 2, "back under the limit: quiet"
    # context unreadable (no transcript known) = the same alarm, never silent
    e = Env({}, roles=("inbox",)); e.alarms = []; e.sf = runs / "h13-unread.json"
    run13(e, NOW); run13(e, NOW + 31 * 60); assert len(e.alarms) == 1 and "cannot be read" in e.alarms[0][1], e.alarms
    # inbox: a hand-started session idle for hours, first prompt not the role's, found by its name (the 'no transcript found' fix)
    hand2 = t / "hand2"; ip = H.transcript_path(hand2, "/w/inbox", "ib")
    write(ip, [json.dumps({"type": "custom-title", "customTitle": "oren-inbox"}), user("a new idea", NOW - 7200), asst(5)])
    os.utime(ip, (NOW - 7200, NOW - 7200))
    assert H.find_transcript("inbox", {}, hand2, "/w/inbox", NOW, known, UE.classify) == ip
    assert H.find_transcript("inspector", {}, hand2, "/w/inbox", NOW, known, UE.classify) is None
    # #3554: the stamped title <role>-DDMM-HHMM finds the same role as the old title
    hand2n = t / "hand2n"; ipn = H.transcript_path(hand2n, "/w/inbox", "ibn")
    write(ipn, [json.dumps({"type": "custom-title", "customTitle": "pfx-inbox-1112-0930"}), user("a new idea", NOW - 7200), asst(5)])
    os.utime(ipn, (NOW - 7200, NOW - 7200))
    assert H.find_transcript("inbox", {}, hand2n, "/w/inbox", NOW, known, UE.classify) == ipn, "new stamped title"
    assert H.find_transcript("inspector", {}, hand2n, "/w/inbox", NOW, known, UE.classify) is None
    os.utime(ip, (NOW - 3 * 86400, NOW - 3 * 86400))
    assert H.find_transcript("inbox", {}, hand2, "/w/inbox", NOW, known, UE.classify) is None, "older than a day: not this session"
    # #1812: a hand-started control session found by find_transcript is recorded (record_session) so the usage table attributes its tokens; a recorded one is not re-recorded
    hroot = t / "hand3"; hc3 = "/w/inbox"; hp3 = H.transcript_path(hroot, hc3, "hand-sid"); write(hp3, [user(RC.INBOX_PROMPT, NOW - 100), asst(5)]); os.utime(hp3, (NOW - 100, NOW - 100))
    rec = []; e = Env({}, roles=("inbox",)); dd = e.d(NOW); dd.update(root=hroot, cwd=lambda r: hc3, known={"inbox": RC.INBOX_PROMPT}, classify=UE.classify, adopt=lambda r, sid, c: rec.append((r, sid, c)))
    H.tick(dd); assert rec == [("inbox", "hand-sid", hc3)], f"a hand-started session must be recorded: {rec}"
    rec.clear(); dd["sessions"] = {"inbox": {"session": "hand-sid", "cwd": hc3, "started": 1}}; H.tick(dd); assert rec == [], "already recorded: not again"
    ra = runs / "adopt"; RC.record_session(ra, "inbox", "hand-sid", hc3); import usage_entities as UE2
    assert UE2.control_session_map(ra) == {"hand-sid": "inbox"}
    # #1654: a control session that NEVER goes idle (status working all the time): over the limit 5+ min and the owner quiet -> ONE HANDOFF NOW, then the refresh
    # a short wait later, without waiting for a turn end; the owner writing in the last minutes (#1353) holds everything back; a role that is only busy-by-screen is untouched
    def never_idle(owner_min_ago, state="working", **k):
        e = Env(setup(tokens=180_000, owner_min_ago=owner_min_ago, roles=("orchestrator",)), state=state, ms=5000, roles=("orchestrator",), **k)
        e.alarms = []; e.sf = runs / f"h1654-{owner_min_ago}-{state}-{len(os.listdir(runs))}.json"
        def fresh(role, force=False, mid_turn=False, sent_at=None, **kw): e.refreshed.append(role); e.kw = (mid_turn, sent_at); e.sess = setup(tokens=1000, owner_min_ago=owner_min_ago, roles=("orchestrator",)); return 0, "ok"      # a real refresh starts a small new session
        e.refresh = fresh; return e
    e = never_idle(25)
    for i in range(0, 3000, 60): e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)
    hn = [x for x in e.sent if x[1].startswith("HANDOFF NOW")]; assert len(hn) == 1 and "orchestrator" in hn[0][1], e.sent
    assert e.refreshed == ["orchestrator"], "a never-idle session is handed off at the next quiet moment, no turn end needed"
    assert e.kw[0] is True and isinstance(e.kw[1], (int, float)), "#1654 review: the real refresh gets mid_turn + the HANDOFF NOW time (it refuses 'working' otherwise)"
    e = never_idle(1)                                    # the owner wrote 1 min ago (never longer ago in this run): not a quiet moment
    for i in range(0, 3000, 60): e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)
    hn = [x for x in e.sent if x[1].startswith("HANDOFF NOW")]; assert len(hn) == 1 and "tell the owner" in hn[0][1] and not e.refreshed, ("#5063: asked to save and tell him, not restarted", e.sent, e.refreshed)
    e = never_idle(25)
    for i in range(0, 240, 60): e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)       # only 4 min over the limit: not yet (handoff_never_idle_after_min)
    assert not any(x[1].startswith("HANDOFF NOW") for x in e.sent) and not e.refreshed
    e = never_idle(25, state="blocked")                  # an open dialog: never typed into, never refreshed
    for i in range(0, 3000, 60): e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)
    assert not any(x[1].startswith("HANDOFF NOW") for x in e.sent) and not e.refreshed
    e = never_idle(25); e.cfg["handoff_never_idle"] = False       # the switch restores the old behaviour
    for i in range(0, 3000, 60): e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)
    assert not any(x[1].startswith("HANDOFF NOW") for x in e.sent) and not e.refreshed
    assert H.refresh_due(tokens=400000, threshold=300000, status="working", status_ms=1000, idle_s=180, screen_still_s=1, owner_age_min=30, quiet_min=20, never_idle=True) == ""
    assert H.refresh_due(tokens=400000, threshold=300000, status="working", status_ms=1000, idle_s=180, screen_still_s=1, owner_age_min=1, quiet_min=2, never_idle=True), "owner active still blocks"
    print("ok #1654 never-idle handoff")
    # ---- #4810: a skip-save role (the orchestrator) with a fresh handoff file: idle = restarted without notice or HANDOFF NOW (skip_save);
    # busy = never restarted mid-turn on it (waits for idle); over the hard size and busy = the old HANDOFF NOW ask
    def skip_env(fresh_s, hard=False, state="done"):
        e = never_idle(60, state=state); e.ms = 400000; rr = runs / f"r4810-{next(SEQ)}"; (rr / "roles").mkdir(parents=True); e.sf = rr / "handoff.json"; e.kw4810 = []
        if hard: e.cfg["handoff_hard_tokens"] = 150_000
        def fresh(role, force=False, **kw): e.refreshed.append(role); e.kw4810.append(kw); e.sess = setup(tokens=1000, owner_min_ago=60, roles=("orchestrator",)); return 0, "ok"
        e.refresh = fresh; e.live = rr / "roles" / "orchestrator-state.md"; e.live.write_text("x"); e.fresh_s = fresh_s; return e
    def skip_run(e):
        for i in range(0, 3000, 60):
            if e.refreshed: break
            os.utime(e.live, (NOW - 3000 + i - e.fresh_s,) * 2); e.screen = f"redraw {i}"; e.run(NOW - 3000 + i)
    for hard in (False, True):
        e = skip_env(120, hard); skip_run(e)      # fresh + idle: restarted, no notice, no HANDOFF NOW
        assert e.refreshed == ["orchestrator"] and not e.sent, (hard, e.sent, e.refreshed)
        assert e.kw4810[0].get("skip_save") is True and "mid_turn" not in e.kw4810[0], e.kw4810
    e = skip_env(120, state="working"); skip_run(e)      # fresh + working (never idle), under the hard size: no restart, no ask, it waits
    assert not e.refreshed and not any(x[1].startswith("HANDOFF NOW") for x in e.sent), (e.sent, e.refreshed)
    e = skip_env(120, hard=True, state="working"); skip_run(e)      # fresh + working over the hard size: the old ask first, never a restart on the old file
    assert any(x[1].startswith("HANDOFF NOW") for x in e.sent) and all("skip_save" not in k for k in e.kw4810), (e.sent, e.kw4810)
    assert all(k.get("mid_turn") for k in e.kw4810), "a restart of the busy role only after its HANDOFF NOW (mid_turn + sent_at)"
    e = skip_env(20 * 60, state="working"); skip_run(e)      # stale + working: the old never-idle ask
    assert any(x[1].startswith("HANDOFF NOW") for x in e.sent) and all("skip_save" not in k for k in e.kw4810), e.sent
    e = skip_env(120, state="working"); e.cfg["handoff_skip_save_roles"] = []; skip_run(e)      # the switch: the old behaviour
    assert any(x[1].startswith("HANDOFF NOW") for x in e.sent) and all("skip_save" not in k for k in e.kw4810)
    print("ok #4810 no notice and no save turn for a fresh skip-save role")
    # ---- #4839: the inspector, inbox and executor are on the one-call path too (same start pack prompt): an idle one with a fresh handoff
    # is restarted with skip_save and gets no notice; with a stale handoff it keeps the old notice
    assert H.skip_save_roles({}) == ("orchestrator", "inspector", "inbox", "executor"), H.skip_save_roles({})
    for r4839 in ("inspector", "inbox", "executor"):
        for fresh_s in (120, 20 * 60):
            rr = runs / f"r4839-{next(SEQ)}"; (rr / "roles").mkdir(parents=True)
            e = Env(setup(tokens=180_000, owner_min_ago=60, roles=(r4839,)), roles=(r4839,)); e.sf = rr / "handoff.json"; kw39 = []
            def fresh39(role, force=False, **kw): e.refreshed.append(role); kw39.append(kw); return 0, "ok"
            e.refresh = fresh39; lf = rr / "roles" / f"{r4839}-state.md"; lf.write_text("x")
            e.state = "working"; os.utime(lf, (NOW - fresh_s,) * 2); e.run(NOW)      # over the limit and busy: the notice only when the file is stale
            assert bool(e.sent) == (fresh_s > 900), (r4839, fresh_s, e.sent)
            e.state = "done"
            for i in range(0, 900, 60):
                if e.refreshed: break
                os.utime(lf, (NOW + i - fresh_s,) * 2); e.run(NOW + i)
            if fresh_s < 900: assert e.refreshed == [r4839] and kw39[0].get("skip_save") is True, (r4839, e.refreshed, kw39, e.logs[-3:])
            else: assert all("skip_save" not in k for k in kw39), (r4839, kw39)
    print("ok #4839 one-call restart for the inspector, inbox and executor")
    # ---- #4839: owner-task workers: ONE progress-file notice per crossing of handoff_owner_task_tokens, never a restart
    tabs = H.owner_task_tabs([{"name": "owner-task-77", "address": "t:1", "state": "live"}, {"name": "owner-task-78", "address": "t:2", "state": "dead"},
                              {"name": "inspector", "address": "t:3", "state": "live"}, {"name": "owner-task-x", "address": "t:4", "state": "live"}])
    assert tabs == {"owner-task-77": "t:1"}, tabs
    otp = t / "ot" / "s77.jsonl"; ot_sent, ot_logs = [], []
    def ot_run(tokens, now, owner_ago_s=3600, cfg=None, sf=runs / "h4839.json"):
        write(otp, [user("go", now - owner_ago_s), asst(tokens)])
        return H.owner_task_tick(dict(tabs=tabs, cfg=cfg or {}, now=now, find=lambda name: otp if name == "owner-task-77" else None,
                                      send=lambda a, x: ot_sent.append((a, x)), log=ot_logs.append, state_file=sf))
    assert ot_run(100_000, NOW) == [] and not ot_sent, "under 120k: nothing"
    assert ot_run(121_000, NOW, owner_ago_s=30) == [] and not ot_sent, "the owner wrote 30 s ago: wait (he may be typing)"
    assert ot_run(121_000, NOW + 60) == ["owner-task-77"] and len(ot_sent) == 1, ot_sent
    a, x = ot_sent[0]
    assert a == "t:1" and "C:/work/Oren_study/reports/owner-task-77-progress.md" in x and x.startswith("Context notice: 121k") and "restart" in x, x
    assert H.FACTORY_RE.match(x[:60]), "the notice is never counted as the owner"
    assert ot_run(150_000, NOW + 120) == [] and len(ot_sent) == 1, "once per crossing"
    assert ot_run(40_000, NOW + 180) == [] and ot_run(125_000, NOW + 240) == ["owner-task-77"] and len(ot_sent) == 2, "re-armed after the context fell back (compaction)"
    assert ot_run(200_000, NOW, cfg={"handoff_owner_task_tokens": 0}, sf=runs / "h4839b.json") == [], "0 = off"
    assert ot_run(90_000, NOW, cfg={"handoff_owner_task_tokens": 80_000}, sf=runs / "h4839c.json") == ["owner-task-77"], "the line comes from config"
    print("ok #4839 owner-task progress-file notice")
    # ---- #4964: after the notice, once the progress file is saved and the turn ended (owner quiet, no sub-agent), the tab restarts fresh; never before
    prog = t / "prog-77.md"; restarts, st77, sf2 = [], {"s": "working"}, runs / "h4964.json"
    def ot_run2(tokens, now, saved=None, owner_ago_s=3600, cfg=None, mt=None):
        write(otp, [user("go", now - owner_ago_s), asst(tokens)]); os.utime(otp, (mt if mt is not None else now - 600,) * 2)
        return H.owner_task_tick(dict(tabs=tabs, cfg=cfg or {}, now=now, find=lambda name: otp if name == "owner-task-77" else None, send=lambda a, x: ot_sent.append((a, x)),
                                      log=ot_logs.append, state_file=sf2, restart=lambda n, a, i: restarts.append((n, a, i)) or (True, ""), saved=lambda i: saved, status=lambda n: st77["s"]))
    B = NOW + 10_000; n0 = len(ot_sent)
    assert ot_run2(130_000, B) == ["owner-task-77"] and len(ot_sent) == n0 + 1 and not restarts, "first the notice, no restart in the same pass"
    assert ot_run2(130_000, B + 60, saved=B - 5) == [] and not restarts, "the file was saved BEFORE the notice: no restart"
    assert ot_run2(130_000, B + 90, saved=B + 30) == [] and not restarts, "saved, but the worker is still working: wait"
    st77["s"] = "idle"
    assert ot_run2(130_000, B + 120, saved=B + 30, owner_ago_s=30) == [] and not restarts, "the owner wrote 30 s ago: wait"
    assert ot_run2(130_000, B + 120, saved=B + 30, mt=B + 100) == [] and not restarts, "transcript changed 20 s ago: the turn has not really ended"
    assert ot_run2(130_000, B + 120, saved=B + 30, cfg={"handoff_owner_task_restart": False}) == [] and not restarts, "switch off: the notice only"
    assert ot_run2(130_000, B + 120, saved=B + 30) == ["owner-task-77"] and restarts == [("owner-task-77", "t:1", "77")], restarts
    assert any("restarted fresh" in l for l in ot_logs) and len(ot_sent) == n0 + 1
    assert ot_run2(130_000, B + 180, saved=B + 30) == [] and len(restarts) == 1, "the old transcript is still seen right after: not restarted again"
    assert ot_run2(40_000, B + 240) == [] and ot_run2(130_000, B + 300) == ["owner-task-77"] and len(ot_sent) == n0 + 2, "a later crossing: a new notice"
    assert ot_run2(130_000, B + 300 + 1300, saved=None) == ["owner-task-77"] and len(ot_sent) == n0 + 3 and len(restarts) == 1, "no save in 20 min: the notice goes out again, no restart"
    print("ok #4964 owner-task restart fresh from the progress file")
    # ---- #5015: a failed restart is final for that tab (exactly one notice + ONE orchestrator alarm, no repeats in 24 h); a worker that said RESULT: DONE gets no notice
    fails, al5015, sf3 = [], [], runs / "h5015.json"; st77["s"] = "idle"
    def ot_run3(tokens, now, saved=None, said="working on it", tabs3=None):
        write(otp, [user("go", now - 3600), asst(tokens), json.dumps({"type": "assistant", "isSidechain": False, "timestamp": iso(now - 600),
              "message": {"content": [{"type": "text", "text": said}]}})]); os.utime(otp, (now - 600,) * 2)
        return H.owner_task_tick(dict(tabs=tabs if tabs3 is None else tabs3, cfg={}, now=now, find=lambda name: otp if name == "owner-task-77" else None,
                                      send=lambda a, x: ot_sent.append((a, x)), log=ot_logs.append, state_file=sf3, alarm=al5015.append,
                                      restart=lambda n, a, i: fails.append(n) or (False, "model of the old terminal unknown"), saved=lambda i: saved, status=lambda n: st77["s"]))
    C = NOW + 50_000; n0 = len(ot_sent)
    assert ot_run3(130_000, C) == ["owner-task-77"] and len(ot_sent) == n0 + 1
    assert ot_run3(130_000, C + 120, saved=C + 30) == [] and fails == ["owner-task-77"], fails
    assert len(al5015) == 1 and "owner-task-77" in al5015[0] and "model of the old terminal unknown" in al5015[0], al5015
    for k in range(1, 24 * 6):      # every 10 min for 24 h, with fresh saves too: nothing more
        ot_run3(130_000 + k, C + 120 + k * 600, saved=C + 120 + k * 600 - 60)
    assert len(ot_sent) == n0 + 1 and len(fails) == 1 and len(al5015) == 1, (len(ot_sent) - n0, fails, al5015)
    assert ot_run3(130_000, C + 90_000, tabs3={}) == [] and "owner-task-77" not in json.loads(sf3.read_text()).get("_ot_failed", {}), "the tab is gone: the record goes too"
    sf3.unlink(); n0 = len(ot_sent)
    assert ot_run3(130_000, C + 100_000, said="All merged.\nRESULT: DONE https://x/pr/1") == [] and len(ot_sent) == n0, "RESULT: DONE: no notice"
    assert ot_run3(130_000, C + 100_060) == ["owner-task-77"] and len(ot_sent) == n0 + 1, "working again (no DONE): the notice goes out"
    print("ok #5015 failed restart recorded once; RESULT: DONE gets no notice")
    # ---- #5200: a failed record written before the fix (a bare time, no reason: all were "model of the old terminal unknown") is tried again; a new one is final
    sf3.write_text(json.dumps({"_ot_failed": {"owner-task-77": C}})); n0, f0 = len(ot_sent), len(fails)
    assert ot_run3(130_000, C + 110_000) == ["owner-task-77"] and len(ot_sent) == n0 + 1, "the notice goes out again"
    assert ot_run3(130_000, C + 110_120, saved=C + 110_030) == [] and len(fails) == f0 + 1, "and the restart is tried again"
    assert json.loads(sf3.read_text())["_ot_failed"]["owner-task-77"] == "model of the old terminal unknown"
    assert ot_run3(130_000, C + 111_000, saved=C + 110_900) == [] and len(fails) == f0 + 1 and len(ot_sent) == n0 + 1, "a new failure is final"
    print("ok #5200 old failed record tried again")
    # ---- #1353: a role share is SOFT: going over it never blocks or delays the owner, express/P0 or a merge
    for who, ago in (("owner message", 1), ("owner answer", 1.5)):
        e = req_env(owner_min_ago=ago); e.run(NOW); assert not e.refreshed, f"{who} {ago} min ago: the usage refresh waits, the owner is never interrupted"
    e = req_env(owner_min_ago=1); e.run(NOW); assert not any("HANDOFF NOW" in x for _, x in e.sent), "no text typed into a session while the owner is talking"
    src = lambda n: (Path(__file__).resolve().parent / n).read_text(encoding="utf-8")
    for n in ("runner.py", "merge_ok.py", "lanes.py", "remote.py"):
        if (Path(__file__).resolve().parent / n).exists():
            assert not re.search(r"control_over_limit|usage_alarm\.json|UE\.alarms|usage_by_entity", src(n)), f"{n}: a usage share must never gate express/P0 or a merge"
    # the usage refresh never uses force (only the context size does), so it can never skip the owner-quiet or busy guards
    why = H.refresh_due(tokens=130000, threshold=120000, status="done", status_ms=300000, idle_s=180, screen_still_s=200, owner_age_min=1, quiet_min=2, force=False)
    assert why == "owner active", why
    # the alarm and the handoff text ask for a handoff at a quiet moment, never to stop serving the owner
    for txt in (RC.handoff_now_text("inspector", "/w/handoff.py"), H.HANDOFF_NOW.format(role="inspector")):
        assert "HANDOFF NOW" in txt and "owner" in txt and "start nothing new" not in txt and "idle" not in txt.lower(), txt
    # no refresh without a handoff saved AFTER the last owner message (checked again just before the kill)
    import tempfile as _tf
    live = Path(_tf.mkdtemp()) / "state.md"; live.write_text("x")
    def wr(hand_ts, owner_ts, **kw):
        os.utime(live, (1, 1))
        return RC.refresh("inspector", dict(hc=lambda *a: (0, ""), find=lambda r: {"address": "a", "status": "done"}, start=lambda r: 0,
         live_file=live, queue="", patterns=None, wait_min=0.01, now=lambda: hand_ts, sleep=lambda s: os.utime(live, (hand_ts, hand_ts)),
         tell=lambda *a: None, log=lambda m: None, state_file=t / "x2.json", owner_last=lambda: owner_ts, **kw))
    assert wr(1000, 2000)[0] == 4, "the owner wrote after the handoff: nothing killed, retry"
    assert wr(1000, 500)[0] == 0, "handoff newer than the owner's last message: refreshed"
    # no restart loop: after a refresh the same role waits the configured gap, also for a usage request
    e = req_env(); e.sf.write_text(json.dumps({"inspector": NOW - 1800, "_req": {"inspector": NOW - 500}})); e.run(NOW)
    assert not e.refreshed, "refreshed 30 min ago: no second restart inside handoff_every_h"
    e.cfg["handoff_every_h"] = 0.25; e.run(NOW + 1); assert e.refreshed == ["inspector"], "the gap comes from config"
    # the daily report line: refreshes and any work they delayed
    ev = [{"ts": NOW - 100, "role": "inspector", "kind": "refreshed", "secs": 90}, {"ts": NOW - 50, "role": "inspector", "kind": "deferred", "why": "owner wrote after the handoff"},
          {"ts": NOW - 90000, "role": "inbox", "kind": "refreshed", "secs": 10}]
    line = H.refresh_line(ev, NOW)
    assert line.startswith("REFRESH:") and "inspector 1" in line and "deferred inspector 1" in line and "inbox" not in line, line
    assert H.refresh_line([], NOW) == "REFRESH: none in the last 24 h"
    # #1213: the inspector role doc says: no recurring cron unless the owner asks
    doc = (Path(__file__).resolve().parents[2] / "docs" / "roles" / "INSPECTOR_HANDOFF.template.md").read_text(encoding="utf-8")
    assert "creates no recurring cron" in doc and "unless the owner asks" in doc

    # ---- #2098: hard cap for a busy control session, context notice, 30-min alarm, read-in line
    def busy160(tokens):
        sess = {"inspector": {"session": "s-inspector", "cwd": cwd["inspector"], "started": 1}}
        write(H.transcript_path(root, cwd["inspector"], "s-inspector"), [user("go", NOW - 900), asst(tokens)])
        e = Env(sess, state="working"); e.cfg = {"handoff_hard_tokens": 200000}; e.sf = runs / f"h2098-{next(SEQ)}.json"; return e
    e = busy160(160000)
    for i in range(6): e.run(NOW + i * 60);
    assert not e.refreshed, "160k and busy: not restarted"
    notes = [x for x in e.sent if x[1].startswith("Context notice")]
    assert len(e.sent) == 1 and len(notes) == 1 and "160k" in notes[0][1], e.sent
    e = busy160(210000)
    e.run(NOW); assert not e.refreshed and len(e.sent) == 1 and e.sent[0][1].startswith("HANDOFF NOW"), "hard cap and busy: handoff requested first, nothing restarted yet"
    e.run(NOW + 130); assert e.refreshed == ["inspector"], "after the handoff wait the busy session is restarted (the real refresh kills only after the handoff file is newer than HANDOFF NOW)"
    # the real refresh: busy session over the hard cap restarts only after HANDOFF SAVED (the live file newer than the request)
    def real(hard):
        R = {"killed": 0, "t": [NOW]}
        live = t / f"live-{next(SEQ)}.md"; live.write_text("old"); os.utime(live, (NOW - 100, NOW - 100))
        def sleep(x):
            R["t"][0] += x
            if R["t"][0] >= NOW + 20: live.write_text("new"); os.utime(live, (R["t"][0], R["t"][0]))
        def hc(*a):
            if a[0] == "kill": R["killed"] += 1
            return 0, ""
        dd = dict(hc=hc, find=lambda r: {"address": "x", "status": "working"}, start=lambda r: 0, live_file=live, queue="", patterns=[], wait_min=5,
                  now=lambda: R["t"][0], sleep=sleep, tell=lambda *a: None, log=lambda m: None, state_file=t / f"st-{next(SEQ)}.json", force=True, mid_turn=True, sent_at=NOW)
        return RC.refresh("inspector", dd), R
    (rc, line), R = real(True); assert rc == 0 and R["killed"] == 1 and R["t"][0] >= NOW + 20, "restart after the handoff was saved, not before"
    # over the limit 30 min: ONE alarm per hour
    e = Env(setup(tokens=180_000, owner_min_ago=1), state="working", ms=5000); e.cfg = {"handoff_hard_tokens": 0, "handoff_never_idle": False}; e.sf = runs / f"h2098-{next(SEQ)}.json"
    for i in range(0, 95): e.screen = f"r{i}"; e.run(NOW + i * 60)
    assert len(e.alarms) == 2, f"over the limit 95 min: alarm at 30 min and again after 1 h (not every tick): {len(e.alarms)}"
    # the restart sends the role a read-in line (handoff show)
    for r in RC.CONTROL:
        argv = RC.control_argv(r, "/mc", "/mc/plug", "claude", "python", "/mc/w.py", "/mc/m")[1]
        assert any("handoff.py show " + r in str(x) for x in argv), f"{r}: the start prompt must tell it to run handoff show"

    # ---- #4199: lines the factory itself sends are not the owner's; a real owner line still counts
    f = t / "factory.jsonl"
    write(f, [user("hello", NOW - 7200)] + [user(x, NOW - 60) for x in (
        "HANDOFF NOW: update your state file, run `python h.py save inbox`, reply HANDOFF SAVED.",
        "Context notice: 150k tokens, hand-off at the next quiet moment",
        "WATCHDOG: control tab x runs a session", "ALARM: something", "HANDOFF ALARM: auto refresh failed",
        "<hc> exited with code 1", "  HANDOFF NOW: indented")])
    assert abs(H.owner_last(f) - (NOW - 7200)) < 1, "factory lines (HANDOFF NOW, Context notice, WATCHDOG/ALARM, <hc> exit) are not owner messages"
    write(f, [user("hello", NOW - 7200)] + [user(x, NOW - 60) for x in (
        '<pasted_content id="a1">\n<hc from="x">hi</hc>', "<pasted_content id=\"b\">HANDOFF NOW: x", "<pasted_content>\n<hc> exited with code 1",
        "<task-notification>\n<summary>done</summary>", "STUCK #12: window w waits", "SOS #5 (standing task)", "#7: merged, but it is not a game issue",
        "#7 parked: waiting for you", "#7 owner question (x): y")])
    assert abs(H.owner_last(f) - (NOW - 7200)) < 1, "pasted factory lines, task notifications, STUCK/SOS/#n templates are not owner messages"
    write(f, [user("hello", NOW - 7200), user("#4199: please look at the screen", NOW - 40), user("<pasted_content id=\"z\">my own notes about the game", NOW - 30)])
    assert abs(H.owner_last(f) - (NOW - 30)) < 1, "a real owner paste and an owner line that starts with an issue number still count"
    write(f, [user("hello", NOW - 7200), user("HANDOFF NOW: x", NOW - 60), user("please look at this", NOW - 30)])
    assert abs(H.owner_last(f) - (NOW - 30)) < 1, "a real owner line after the save still counts"
    write(f, [user("HANDOFF NOW: x", NOW - 60)]); assert H.owner_last(f) is None
    # a real owner line after the save blocks the restart (recover.refresh, checked at the kill)
    assert wr(1000, 2000)[0] == 4, "real owner line after the save: nothing killed"
    # ---- #4199: 3 deferrals in a row: back off, ONE alarm naming the reason, no HANDOFF NOW until the backoff ends
    e = req_env(rc=4); e.orch_alarm = lambda r, tx: e.alarms.append((r, tx)); e.run(NOW)
    e.run(NOW + 60); e.run(NOW + 120)
    assert len(e.refreshed) == 3, "deferrals 1-3 retry on the next ticks"
    assert len(e.alarms) == 1 and "deferred" in e.alarms[0][1] and "refresh inspector" in e.alarms[0][1], e.alarms
    e.run(NOW + 180); e.run(NOW + 600); assert len(e.refreshed) == 3 and len(e.alarms) == 1, "backed off: no further refresh ask, no second alarm"
    e.rc = 0; e.run(NOW + 3 * 3600); assert len(e.refreshed) == 4, "after the backoff it tries again"
    assert "defers" not in json.loads(e.sf.read_text()).get("_auto", {}).get("inspector", {}), "success clears the deferral count"

    # ---- #3430: the executor has its own refresh gap (config.toml), and no CONTEXT-OVER line while only that gap holds the refresh
    import tomllib
    REAL = tomllib.loads((Path(__file__).parent / "config.toml").read_text(encoding="utf-8"))
    def gap_env(role, ago_h):
        e = due_env(roles=(role,)); e.cfg = {"handoff_hard_tokens": 0, "handoff_every_h": REAL["handoff_every_h"], "handoff_every_h_role": REAL["handoff_every_h_role"]}
        e.sf = runs / f"h3430-{next(SEQ)}.json"; e.sf.write_text(json.dumps({role: NOW - ago_h * 3600}), encoding="utf-8"); return e
    assert REAL["handoff_every_h_role"]["executor"] == 1.5 and REAL["handoff_every_h_role"]["orchestrator"] == 1.5 and REAL["handoff_every_h"] == 4
    e = gap_env("executor", 2); e.run(NOW); assert e.refreshed == ["executor"], "#3430: executor over the limit, refreshed 2 h ago -> refreshed"
    e = gap_env("executor", 1); e.run(NOW); assert not e.refreshed, "#3430: executor refreshed 1 h ago -> not yet"
    e = gap_env("inspector", 2); e.run(NOW); assert not e.refreshed, "#3430: a role with no override keeps the 4 h gap"
    e = gap_env("executor", 0.2); e.run(NOW); e.run(NOW + 31 * 60)
    assert not e.refreshed and not any("CONTEXT-OVER" in a[1] or "not refreshed" in a[1] for a in e.alarms), ("only the gap holds it: no over line", e.alarms)
    e = gap_env("executor", 3); e.state = "working"; e.run(NOW); e.run(NOW + 31 * 60)
    assert not e.refreshed and len(e.alarms) == 1 and e.alarms[0][0] == "executor", ("gap over, held by another reason (working): the line as today", e.alarms)
    e.run(NOW + 40 * 60); assert len(e.alarms) == 1, "at most hourly, log only"
    # ---- #3431: a recorded session with no transcript file -> find the real one (never an earlier session of the role)
    froot, fcwd, FN = t / "proj3431", "/w/f3431", NOW
    def mk(sid, text, age):
        p = H.transcript_path(froot, fcwd, sid); write(p, [user(text, FN - age), asst(150000, t=FN - age)]); os.utime(p, (FN - age, FN - age)); return p
    cls = lambda prompt, known: "inspector" if "I AM INSPECTOR" in prompt else "other"
    ft = lambda sess: H.find_transcript("inspector", sess, froot, fcwd, FN, {}, cls)
    old_p, real_p = mk("old-s", "I AM INSPECTOR", 120), mk("real-s", "I AM INSPECTOR", 30)
    assert ft({"inspector": {"session": "rec-s", "cwd": fcwd, "history": []}}) == real_p, "#3431 1: recorded id has no file -> the real transcript of the role"
    assert ft({"inspector": {"session": "rec-s", "cwd": fcwd, "history": ["old-s", "real-s"]}}) is None, "#3431 2: an earlier session of the role (history) is never returned"
    rec_p = mk("rec-s", "I AM INSPECTOR", 300)
    assert ft({"inspector": {"session": "rec-s", "cwd": fcwd, "history": []}}) == rec_p, "#3431 5: the recorded file exists -> returned although a newer one of the role exists"
    rec_p.unlink()
    # 3 + 4: through a tick: adopt gets the real id, context read from that file; nothing matches -> plain log, no adopt, time fallback
    e = Env({"inspector": {"session": "rec-s", "cwd": fcwd, "history": []}}); e.sf = runs / "h3431.json"; adopted = []
    def tick3431(root_, sess, now):
        dd = e.d(now); dd.update(root=root_, cwd=lambda r: fcwd, known={}, classify=cls, sessions=sess, adopt=lambda r, sid, c: adopted.append((r, sid, c))); return H.tick(dd), dd
    _, dd = tick3431(froot, e.sess, FN)
    assert adopted == [("inspector", "real-s", fcwd)] and dd["_ctx"]["inspector"] == 150000, ("#3431 3", adopted, dd["_ctx"])
    adopted.clear(); e.logs.clear(); e.mem.clear()
    _, dd = tick3431(t / "empty-proj", {"inspector": {"session": "zzz", "cwd": fcwd, "history": []}}, FN)
    assert not adopted and any("no transcript found for inspector" in l for l in e.logs), ("#3431 4", adopted, e.logs)
    # ---- #5063: the owner is talking to a role: the size rule never restarts it (below handoff_owner_hold_tokens)
    def talk(owner_min_ago, tokens=171_000, state="done", role="inspector"):
        lines = [] if owner_min_ago is None else [user("can you check this?", NOW - owner_min_ago * 60)]
        write(H.transcript_path(root, cwd[role], "s-" + role), lines + [asst(tokens)])
        e = Env({role: {"session": "s-" + role, "cwd": cwd[role], "started": 1}}, state=state, roles=(role,)); e.cfg = {"handoff_hard_tokens": 130_000}; e.sf = runs / f"h5063-{next(SEQ)}.json"; return e
    e = talk(3)
    for i in range(3): e.run(NOW + i * 60)
    assert not e.refreshed, "#5063: owner message 3 min ago + 171k = no restart"
    assert len(e.sent) == 1 and e.sent[0][1].startswith("HANDOFF NOW") and "tell the owner in one line" in e.sent[0][1] and "waits" in e.sent[0][1], ("#5063: ONE HANDOFF NOW that has the owner told", e.sent)
    e = talk(None); e.run(NOW - 400); e.run(NOW)
    assert e.refreshed and set(e.refreshed) == {"inspector"} and not e.sent, ("#5063: no owner message + 171k = restart", e.refreshed, e.sent)
    e = talk(3); e.run(NOW); e.run(NOW + 8 * 60)
    assert e.refreshed == ["inspector"], "#5063: 10 min after his last message the restart happens by itself"
    e = talk(3, tokens=260_000); e.run(NOW); assert e.refreshed == ["inspector"], "#5063: far above (250k) the owner no longer holds it"
    e = talk(3, state="working")
    for i in range(3): e.run(NOW + i * 60 * 2)
    assert not e.refreshed and len(e.sent) == 1, ("#5063: busy while he talks: no mid-turn restart after the handoff wait", e.refreshed, e.sent)
    e.run(NOW + 20 * 60); assert not e.refreshed, "#5063: the owner-facing role waits for the end of the turn, also after 10 quiet min"
    e.state = "done"; e.run(NOW + 21 * 60); assert e.refreshed == ["inspector"], "#5063: the turn ended: restarted"
    e = talk(3, state="working", role="orchestrator"); e.run(NOW); assert not e.refreshed; e.run(NOW + 8 * 60)
    assert e.refreshed == ["orchestrator"], "#5063: a never-idle role is restarted mid-turn once he is quiet (its turn never ends)"
    e = talk(3, state="blocked"); e.run(NOW); assert not e.sent and not e.refreshed, "#5063: no text into an open dialog"
    e = talk(3); d = e.d(NOW); d["pending"] = lambda: {"inspector"}; H.tick(d)
    assert not e.refreshed, "#5063: a restart already waiting for its handoff is held too when the owner writes"
    e = talk(3); tp = H.transcript_path(root, cwd["inspector"], "s-inspector")      # much tool output after his message: still held
    big = json.dumps({"type": "user", "timestamp": iso(NOW - 120), "message": {"content": [{"type": "tool_result", "content": "x" * 50_000}]}})
    write(tp, [user("can you check this?", NOW - 180)] + [big] * 30 + [asst(171_000, t=NOW - 60)])
    for i in range(3): e.run(NOW + i * 60)
    assert tp.stat().st_size > 4 * H.TAIL_BYTES and not e.refreshed and len(e.sent) == 1, ("#5063: owner line before the last 256 KB still holds", e.refreshed, e.sent)
    assert H.owner_last(tp, NOW - 600) == NOW - 180 and H.owner_last(tp) is None
    e = talk(3, state="working"); e.roles = ("orchestrator", "inspector"); e.rc = 5      # another role waits for its handoff (rc 5)
    write(H.transcript_path(root, cwd["orchestrator"], "s-orchestrator"), [asst(171_000)])
    e.sess["orchestrator"] = {"session": "s-orchestrator", "cwd": cwd["orchestrator"], "started": 1}
    d_ = e.d(NOW); d_["pending"] = lambda: {"orchestrator"}
    for i in range(4): H.tick({**d_, "now": NOW + i * 60})
    held = [x for x in e.sent if x[0] == "inspector"]
    assert e.refreshed == ["orchestrator"] * 4 and len(held) == 1, ("#5063: rc 5 of another role keeps the hold episode: ONE HANDOFF NOW", e.refreshed, held)
    print("ok #5063 owner hold")

print("test_handoff_auto: ok")
