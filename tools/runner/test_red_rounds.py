# #303: repeated RED reviews never go to the owner. The last fix round uses Opus; still RED -> the orchestrator with all reviews; counted.
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import sys; sys.argv.append("--dry-run")
import inspect, time
from pathlib import Path
import runner as r
import remote as RM
import dashboard as D

# ---- #716: the upgrade ladder replaces the fixed Opus round ----
assert r.FIX_ROUNDS == 2
assert r.LADDER == [("sonnet", "medium"), ("opus", "medium"), ("opus", "high"), ("opus", "xhigh")]      # #4806: Sonnet high is no rung
assert r.next_rung("sonnet", "medium") == ("opus", "medium") and r.next_rung("sonnet", "high") == ("opus", "medium")
for (m, e), want in zip(r.LADDER, r.LADDER[1:] + [r.LADDER[-1]]):           # every step, and the cap
    assert r.next_rung(m, e) == want, (m, e)
assert r.next_rung("opus", "xhigh") == ("opus", "xhigh")
assert r.next_rung("haiku", "medium") == ("opus", "medium") and r.next_rung("sonnet", "low") == ("opus", "medium")   # haiku/low never used: raised first
assert r.next_rung("claude-fable-5-2", "high") == ("claude-fable-5-2", "high")                                       # fable stays
assert r.next_rung("opus", "max") == ("opus", "max")                                                                  # max stays owner-only
assert all(e != "low" and m != "haiku" for m, e in r.LADDER) and all(r.next_rung(m, e)[1] != "low" for m in ("haiku", "sonnet", "opus") for e in ("low", "medium"))
# #1340: from_round=1 is the OFF switch = the old behaviour (every FIX steps up); the default is round 2 (see below)
assert r.fix_rung(1, "sonnet", "medium", from_round=1) == ("opus", "medium")
assert r.fix_rung(2, "sonnet", "medium", from_round=1) == ("opus", "high")               # round 2 is at least opus-high
assert r.fix_rung(2, "opus", "medium", from_round=1) == ("opus", "xhigh") and r.fix_rung(2, "opus", "xhigh", from_round=1) == ("opus", "xhigh")
assert r.fix_rung(2, "claude-fable-5-2", "medium", from_round=1) == ("claude-fable-5-2", "medium")
# #1654: a review that already gave the concrete fix never runs the round at xhigh; no concrete fix keeps the rung; reviewer rules are untouched
assert r.fix_rung(2, "opus", "medium", concrete=True, from_round=1) == ("opus", "high") and r.fix_rung(2, "opus", "xhigh", concrete=True, from_round=1) == ("opus", "high")
assert r.fix_rung(2, "opus", "medium", concrete=False, from_round=1) == ("opus", "xhigh")
assert r.fix_rung(1, "sonnet", "medium", concrete=True, from_round=1) == ("opus", "medium") and r.fix_rung(2, "sonnet", "medium", concrete=True, from_round=1) == ("opus", "high")
# #1340: the model goes up only on the 2nd FIX: the first FIX keeps the worker's rung (model AND effort), the 2nd is at least opus-high
assert r.fix_rung(1, "sonnet", "medium", from_round=2) == ("sonnet", "medium") and r.fix_rung(1, "sonnet", "high", from_round=2) == ("sonnet", "high")
assert r.fix_rung(1, "opus", "high", from_round=2) == ("opus", "high")                     # never lowers, never steps on round 1
assert r.fix_rung(2, "sonnet", "medium", from_round=2) == ("opus", "high") and r.fix_rung(2, "sonnet", "high", from_round=2) == ("opus", "high")
assert r.fix_rung(2, "opus", "medium", from_round=2) == ("opus", "high") and r.fix_rung(2, "opus", "high", from_round=2, concrete=True) == ("opus", "high")
assert r.fix_rung(1, "claude-fable-5-2", "high", from_round=2) == ("claude-fable-5-2", "high")
assert r.CFG.get("stage_models", {}).get("fix_step_up_round") == 2 and r.fix_step_up_round() == 2          # the default rule is on
assert r.fix_rung(1, "sonnet", "medium") == ("sonnet", "medium") and r.fix_rung(2, "sonnet", "medium") == ("opus", "high")   # fix_rung reads the config
_cfg = r.CFG.get("stage_models")
try:
    r.CFG["stage_models"] = {"fix_step_up_round": 1}                                       # config off switch: the old rule
    assert r.fix_step_up_round() == 1 and r.fix_rung(1, "sonnet", "medium") == ("opus", "medium")
    r.CFG["stage_models"] = {"fix_step_up_round": "x"}; assert r.fix_step_up_round() == 2    # a broken value never raises: the default
    r.CFG["stage_models"] = {}; assert r.fix_step_up_round() == 2
    # the tester stage: Sonnet at every level by the rule; "" = off = the old rule (T3 Opus)
    import tester as _T
    r.CFG["stage_models"] = {"tester": "sonnet"}; assert [r.tester_model(l) for l in ("T1", "T2", "T3")] == ["sonnet"] * 3
    r.CFG["stage_models"] = {"tester": ""}; assert [r.tester_model(l) for l in ("T1", "T2", "T3")] == ["sonnet", "sonnet", "opus"]
    r.CFG["stage_models"] = {"tester": "gpt"}; assert r.tester_model("T3") == "opus"         # unknown model name: off
    r.CFG["stage_models"] = {}; assert r.tester_model("T3") == "sonnet"                      # no key: the rule's default
finally:
    if _cfg is None: r.CFG.pop("stage_models", None)
    else: r.CFG["stage_models"] = _cfg
# the reviewer stage is NOT touched by any stage switch: always Opus (Tier R review rules unchanged)
assert r.floors("reviewer", "sonnet", "low")[0] == "opus" and r.reviewer_model([]) == "opus"
assert r.concrete_fix("review text\nTEST: T1\nVERDICT: FIX add the missing test in test_x.py for the empty list") is True
assert r.concrete_fix("VERDICT: FIX stuff") is False and r.concrete_fix("") is False and r.concrete_fix("TEST: FAIL open the home screen, tap play, nothing happens") is False
# a blocked restart starts one rung above its last run
n_ = 716001
assert r.read_rung(n_) is None
r.write_rung(n_, "sonnet", "high"); assert r.read_rung(n_) is None          # not blocked: no upgrade (e.g. limit requeue)
(r.RUNS / str(n_) / "rung.blocked").write_text("1")
assert r.next_rung(*r.read_rung(n_)) == ("opus", "medium")
# the runner's words: comment + upgraded in fix_done
src = inspect.getsource(r.process_locked)
assert "Runner: upgraded to" in src and "upgraded=up" in src and "fix_rung(rnd, wm, eff, concrete=" in src and "fix_model" not in src
for ev_ in ('stat(n, lane, "review_pass", **me, review_model=', 'stat(n, lane, "review_fix", cause=fcause, sent=causes.sent_cause(verdict, main_red_checks()), tags=causes.point_tags(verdict), **me, review_model='): assert ev_ in src, ev_      # #1340: real reviewer model
assert src.count(".test_fields(n, tester_model(level))") == 3 and "tester.model_for(level)" not in src             # #1340: real tester model
assert "tester.model_for(level)" not in inspect.getsource(r.remote_tester) and "tester_model(level)" in inspect.getsource(r.remote_tester)
assert r.rung_name("opus", "high") == "opus-high" and r.rung_name("claude-fable-5-2", "high") == "fable-high"
print("ok ladder")

# ---- escalation comment: both (all) reviews, the orchestrator, never 'needs a human' ----
body = r.red_escalation(303, ["VERDICT: FIX no test for x", "VERDICT: FIX still no test", "VERDICT: FIX wrong nikud"])
assert "Review 1" in body and "no test for x" in body and "Review 2" in body and "still no test" in body and "wrong nikud" in body
assert "orchestrator" in body and "human" not in body.lower() and "owner" not in body.lower()
long = r.red_escalation(1, ["x" * 9000, "y" * 9000, "z" * 9000])
assert len(long) < 12000                                                 # fits in one issue comment
print("ok escalation text")

# ---- process(): the escalation path labels for the orchestrator, records the event, never ready-for-human ----
src = inspect.getsource(r.red_after_rounds)      # the escalation step (#4347: moved out of process_locked so a test runs it for real)
assert "red_after_rounds(" in inspect.getsource(r.process_locked) and "needs a human" not in src and "red_escalation(" in src and '"red_escalated"' in src
assert "ready-for-human" not in inspect.getsource(r.block) and r.stuck_labels() == ["blocked", "needs-orchestrator"]
print("ok process wiring")

# ---- remote: the Opus round starts a fresh cloud session with that model (a session cannot change model) ----
calls = []
def _start(n, t, c, model=None): calls.append(("start", model)); return {"ok": True, "session": "s2"}
done = lambda: {"state": "done", "line": "RESULT: DONE https://p"}
sent = []
assert r.remote_fix(7, "s1", "FIX x", lambda s, x: sent.append(s) or {"ok": True}, _start, done, lambda s: None, lambda: 0, model="opus") == "RESULT: DONE https://p"
assert sent == [] and calls == [("start", "opus")], (sent, calls)
calls.clear()
assert r.remote_fix(7, "s1", "FIX x", lambda s, x: sent.append(s) or {"ok": True}, _start, done, lambda s: None, lambda: 0) == "RESULT: DONE https://p"
assert sent == ["s1"] and calls == []                                    # earlier rounds: same session as before
# model start refused -> retry without the model, the fix still runs
calls.clear()
def _start2(n, t, c, model=None): calls.append(model); return {"ok": model is None, "session": "s3", "error": "bad flag"}
assert r.remote_fix(7, "s1", "FIX x", None, _start2, done, lambda s: None, lambda: 0, model="opus") == "RESULT: DONE https://p"
assert calls == ["opus", None], calls
print("ok remote opus round")

# remote.start passes --model to claude
ran = []
def _run(args, **k): ran.append(args); return (0, "Created cloud session https://claude.ai/code/session_ab")
assert RM.start(7, "task", ".", run=_run, model="opus")["ok"]
cmd = next(a for a in ran if "run" in a and "--bg" in a)
assert "--model opus" in " ".join(cmd), cmd
ran.clear(); RM.start(7, "task", ".", run=_run)
assert "--model" not in " ".join(next(a for a in ran if "--bg" in a))
print("ok remote.start model")

# #713: effort in the command lines (cloud start, local claude -p, interactive agent) and in the stat events
ran.clear(); RM.start(7, "task", ".", run=_run, effort="high")
assert "--effort high" in " ".join(next(a for a in ran if "--bg" in a))
ws = []
r.with_effort(lambda n, t, c, **k: ws.append(k) or {"ok": True}, "high")(7, "t", ".", model="opus")
assert ws == [{"effort": "high", "model": "opus"}], ws
sh = []
def _fake_run(cmd, **k): sh.append(cmd); return (0, "ok")
_old = r.run; r.run = _fake_run
try:
    r.claude_hidden("p", ".", ["Read"], None, "sonnet", effort="high")
finally: r.run = _old
assert sh[0][sh[0].index("--effort") + 1] == "high", sh
assert "effort" in inspect.signature(r.agent).parameters and '"--effort"' in inspect.getsource(r.agent)
src = inspect.getsource(r.process_locked)
for ev in ("start", "review_pass", "fix_done", "resolve", "test_pass"):
    assert f'"{ev}"' in src
assert "effort=eff" in src and "model=wm" in src
print("ok effort")

# ---- dashboard counts the escalations (24 h) ----
now = time.time()
ev = [{"ts": now - 600, "issue": 5, "event": "start"}, {"ts": now - 300, "issue": 5, "event": "red_escalated"},
      {"ts": now - 200, "issue": 6, "event": "red_escalated"}, {"ts": now - 90000, "issue": 4, "event": "red_escalated"}]
m = D.model([], [], ev, now, "")
assert m["truth"]["red_escalated"] == 2, m["truth"]
assert "to the orchestrator after 3 RED reviews: 2" in D.text(m)
print("ok dashboard count")
# #3348: a wait block keeps the rung, a model failure climbs; the start event + upgrade comment name the cause
(r.RUNS / str(n_)).mkdir(parents=True, exist_ok=True)
(r.RUNS / str(n_) / "rung.blocked").write_text("wait"); assert r.read_rung(n_) == ("sonnet", "high") and r.read_block_kind(n_) == "wait"
(r.RUNS / str(n_) / "rung.blocked").write_text("model"); assert r.read_block_kind(n_) == "model"
(r.RUNS / str(n_) / "rung.blocked").unlink(); assert r.read_block_kind(n_) is None
src2 = inspect.getsource(r.process_locked)
assert "if upgrade: gh(" in src2 and "if kept" not in src2.split("Runner: upgraded to {rung_name(wm, eff)}")[0].rsplit("\n", 1)[-1]   # a kept rung writes no upgrade comment
print("ok kept rung")
# #3348 fix: block_cause comes only from the rung.blocked kind, never from a budget-shift upgrade
assert '**({"block_cause": bk} if bk else {})' in src2 and '"wait" if kept else "model"' not in src2
print("ok block_cause")

# #3852: the kept/climbed choice is run, not read from source: a `wait` marker keeps the rung, a `model` marker climbs one
(r.RUNS / str(n_)).mkdir(parents=True, exist_ok=True)
r.write_rung(n_, "sonnet", "medium")
(r.RUNS / str(n_) / "rung.blocked").write_text("wait")
assert r.restart_pick(n_, "sonnet", "medium") == ("sonnet", "medium", None, "blocked restart (kept rung: wait or infra)", "wait")
assert not (r.RUNS / str(n_) / "rung.blocked").exists()                      # the marker is consumed
r.write_rung(n_, "sonnet", "medium")
(r.RUNS / str(n_) / "rung.blocked").write_text("model")
assert r.restart_pick(n_, "sonnet", "medium") == ("opus", "medium", "blocked restart (model failure)", None, "model")      # #4806: Sonnet medium climbs straight to Opus medium
(r.RUNS / str(n_) / "rung.blocked").write_text("1")                          # an old marker counts as model
r.write_rung(n_, "opus", "high"); assert r.restart_pick(n_, "opus", "high")[:2] == ("opus", "xhigh")
assert r.restart_pick(n_ + 1000, "sonnet", "medium") == ("sonnet", "medium", None, None, None)   # no earlier run: untouched
print("ok restart_pick")

# #3852: drift guard: every `raise Blocked(<text>)` in runner.py and its split modules (#5019: `R.Blocked` and `TestsPending` too) is classified by block_kind; the model failures are exactly the listed ones
import ast, causes
def _exc(f): return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""      # Blocked or R.Blocked
trees = [ast.parse(p.read_text(encoding="utf-8")) for p in sorted(Path(r.__file__).parent.glob("runner*.py"))]      # #4912: raises move to runner_*.py
def _text(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
    if isinstance(node, ast.JoinedStr): return "".join(_text(v) if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)): return _text(node.left)
    return None                                                              # a computed reason (res, verdict ...): not checkable here
texts = [t for tree in trees for nd in ast.walk(tree) if isinstance(nd, ast.Raise) and isinstance(nd.exc, ast.Call) and _exc(nd.exc.func) in ("Blocked", "TestsPending")
         and nd.exc.args and (t := _text(nd.exc.args[0])) is not None]
assert len(texts) > 15, texts
assert sum("no review is started" in t for t in texts) == 2, texts      # #5019: both texts of the tests gate are seen
MODEL_TEXTS = {"cloud worker silent {} min ({}); already auto-resumed {} times",
               "auto-resume: no open PR for #{}",
               "worker said DONE but no open PR for #%d (lane/%d, the RESULT line's PR, or a PR body 'Fixes #%d')"}
got = {t for t in texts if causes.block_kind(t) == "model"}
assert got == MODEL_TEXTS, ("block_kind drifted from the raise Blocked texts in runner*.py", sorted(got ^ MODEL_TEXTS))
print("ok block_kind drift")
