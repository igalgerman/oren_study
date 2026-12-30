"""The manager's own approval: off by default, forged files refused, the owner's 'no' wins, and it opens only the merge gate.
Run: python3 tools/runner/test_manager_answer.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys, time
from pathlib import Path
import trust
_login = trust.login      # as in test_merge_ok.py: answer records come from the App bot, the rest from the owner
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, manager_answer as A

H1, H2, ME = "a" * 40, "b" * 40, os.getuid()
T = Path(tempfile.mkdtemp(prefix="mgr-")); D = T / "d"; D.mkdir()
SW = {"uid": ME, "kinds": ("tool-fix",), "daily_max": 2}
GOOD = {"pr": 7, "head": H1, "kind": "tool-fix", "decision": "approve", "power": "no", "checker": "opus, a separate run", "why": "small fix, tests green"}
def put(d=GOOD, name=f"7-{H1}.json", mode=0o644):
    p = D / name; p.unlink(missing_ok=True); p.write_text(d if isinstance(d, str) else json.dumps(d), encoding="utf-8"); p.chmod(mode); return p
ok = lambda head=H1, sw=SW, **k: bool(A.decision(7, head, sw, D, **k))

# 1. the decision file
p = put(); assert ok()
assert not ok(H2) and not ok("abc"), "another head"
assert not ok(sw={**SW, "uid": ME + 1}), "written by another user: a forged file"
assert not ok(sw={**SW, "kinds": ()}), "a kind the owner did not pick"
assert not ok(now=time.time() + 3 * 86400) and not ok(now=time.time() - 3600), "too old, or from the future"
assert ok(now=time.time() + 3 * 86400, was=True), "the look back at a merged PR does not ask for the age"
os.utime(p, (1, 1)); assert ok() and not ok(now=time.time() + 3 * 86400), "a time the writer set does not count"
for bad in ({**GOOD, "decision": "ask"}, {**GOOD, "pr": 8}, {**GOOD, "head": H2}, {**GOOD, "why": " "}, {**GOOD, "checker": ""}, {**GOOD, "power": "yes"}, {**GOOD, "power": "unclear"},
            {k: v for k, v in GOOD.items() if k != "power"}, "not json", "[]", " " * 5000): put(bad); assert not ok(), bad
put(mode=0o666); assert not ok(), "others can write it"
p = put(); os.link(p, T / "other"); assert not ok(), "a second name"
p.unlink(); p.symlink_to(T / "other"); assert not ok(), "a link"
p.unlink(); os.mkfifo(p); assert not ok(), "a pipe never blocks the read"
p.unlink(); assert not ok(), "no file"
# the daily cap: the first two approvals of the day count, an "ask" does not
put({**GOOD, "decision": "ask"}, f"0-{H1}.json")
for i, n in enumerate((f"1-{H1}.json", f"2-{H1}.json", f"7-{H1}.json")): put(name=n); time.sleep(0.02)
assert not ok(), "the third of the day waits for the owner"
assert ok(sw={**SW, "daily_max": 3})
for f in D.iterdir(): f.unlink()

# 2. the switch: off without a file of root, and never for root or the factory's own user
S = T / "switch.json"; ON = {"enabled": True, "user": "mgr", "kinds": ["tool-fix"], "daily_max": 2}
class P: pw_uid = ME + 1
def user(n):
    if n != "mgr": raise KeyError(n)
    return P
A.pwd = type("pwd", (), {"getpwnam": staticmethod(user)})
sw = lambda d: (S.write_text(json.dumps(d)), S.chmod(0o644), A.switch(S, root=ME))[2]
assert A.switch(T / "none", root=ME) is None and sw(ON) == {"uid": ME + 1, "kinds": ("tool-fix",), "daily_max": 2}
assert A.switch(S, root=ME + 7) is None, "a switch file that root did not write"
for bad in ({"enabled": False}, {"enabled": "yes"}, {"kinds": []}, {"kinds": ["all"]}, {"kinds": "tool-fix"}, {"daily_max": 0}, {"daily_max": 11}, {"daily_max": True}, {"user": "nobody-here"}, {"user": None}): assert sw({**ON, **bad}) is None, bad
assert sw({**ON, "enabled": False}) is None and A.switch(S, root=ME, was=True), "switched off: no new approval, the past ones stay explained"
P.pw_uid = ME; assert sw(ON) is None, "the factory's own user proves nothing"
if ME: assert A.switch(A.SWITCH) is None or A.SWITCH.exists()

# 3. which PRs: only a small edit of a TOOLS file that names no power, with nothing else in it that is the owner's or the approver's
ASK, RUN, REG = ".claude/hooks/ask_gate.py", "tools/owner_run.py", "tools/owner_scripts/registry/1.json"
F = lambda *ps, **k: [{"path": p, "status": "modified", **k} for p in ps]
PT = lambda *ps, **over: {p: "@@ -1 +1 @@\n-x = 1\n+x = 2\n" for p in ps} | over
kind = lambda files, patches=None, labels=(): A.kind_of(files, labels, patches if patches is not None else PT(*[f["path"] for f in files or []]))
line = lambda p, *ls: {**PT(p), p: "@@ -1 +1 @@\n" + "\n".join(ls) + "\n"}
for good in (F(ASK), F(RUN), F(ASK, "tools/runner/recover.py", "tools/setup/setup.sh", "tools/runner/test_recover.py")): assert kind(good) == "tool-fix", good
assert kind(F(RUN, REG), PT(RUN) | line(REG, '- "status": "pending",', '+ "status": "standing",', '+ "optional": true')) == "tool-fix"
for l in (' "kind": "agent",', ' "file": "x.py",', ' "scope": "all",', ' "status": "done", "kind": "agent",'): assert kind(F(RUN, REG), PT(RUN) | line(REG, "+" + l)) == "", l
import approver, merge_rules
for p in approver.APPROVAL_PATHS + tuple(merge_rules.RULE_PATHS) + approver.MERGE_SYSTEM + ("CLAUDE.md", "FLOW.md", ".claude/hooks/guard.py", ".claude/hooks/new.py", ".github/workflows/tests.yml", ".githooks/pre-push",
          "tools/runner/x_gate.py", "tools/playlog.py", "tools/owner_scripts/1_x.py", "tools/runner/manager_answer.py", "tools/runner/login_watch.py"):
    assert kind(F(p)) == "" or p in A.TOOLS, p
    assert kind(F(ASK, p)) == "" or p in A.TOOLS, p
for bad in ([], None, F(ASK, status="removed"), F(ASK, status="added"), F(ASK, previous="a.py", status="renamed"), F("tools/x.py"), F(ASK) + F("tools/x.py", status="removed")): assert kind(bad) == "", bad
assert kind(F(ASK), {}) == "" and kind(F(ASK, "tools/x.py"), PT(ASK)) == "", "a patch that is not shown"
for l in ("allow = True", "if kind(x): pass", "subprocess.run(c)", "r = agent_ok", "ALLOWED = 1"): assert all(kind(F(ASK), line(ASK, s + l)) == "" for s in "+-"), l
assert kind(F(ASK), line(ASK, *["+x = 1"] * 41)) == "", "too large"
assert kind(F(ASK, "tools/runner/config.toml"), PT(ASK) | line("tools/runner/config.toml", "+max_merge = 9")) == "", "an approval setting"
for l in ("no-automerge", "keep-owner"): assert kind(F(ASK), labels=[{"name": l}]) == "", l
assert kind(F(ASK), labels=[{"name": "owner-merge"}]) == "tool-fix", "the runner itself puts this label on every PR of his"

# 4. the merge gate, through the real owner_q and merge_ok
OQ.CHAT_STATE, OQ.STANDING_STATE = T / "chat.json", T / "standing.json"
loc = lambda d: OQ.CHAT_STATE.write_text(json.dumps(d), encoding="utf-8"); loc({})
def card(pr, head):
    t_ = M.question(pr, head, "t", "PASS", "o/r"); k = OQ.key_of("#5", t_)
    return k, {"body": OQ.body(k, "#5", t_, gates=(5,)), "author": {"login": "igalgerman"}}
(k1, q1), (k2, q2) = card(7, H1), card(7, H2)
ko = OQ.key_of("#5", "Other question?"); qo = {"body": OQ.body(ko, "#5", "Other question?", gates=(5,)), "author": {"login": "igalgerman"}}
real_switch, STATE = A.switch, {"head": H1, "files": F(ASK), "issue": [], "labels": [{"name": "owner-merge"}], "review": True, "rej": "", "sw": SW}
A.DIR = D; A.switch = lambda was=False: STATE["sw"]
R.gh = lambda *a, **k: (0, json.dumps({"headRefOid": STATE["head"], "labels": STATE["labels"]}))
R._approver_files_read = lambda pr, log=None: (STATE["files"], PT(*[f["path"] for f in STATE["files"] or []]), "ok" if STATE["files"] else "failed"); R.ISSUE_LABELS = lambda n, log=None: STATE["issue"]; R.REVIEW_OK = lambda *a: STATE["review"]; R.approver_head_rejected_why = lambda *a, **k: STATE["rej"]
put_up = M.card_put_up; M.card_put_up = lambda pr: False
def gate(*qs, head=H1): return M.gate_state(7, head, [5], read=lambda n: ([], list(qs)))
assert gate() == "closed", "no decision: the card goes to the owner"
put(); assert gate() == "open", "the manager approved this head"
assert M.standing_state(7, H1, [5], read=lambda n: ([], [])) != "open", "never the owner's own approval"
rec = M.gate_record(7, H1, [5], lambda n: ([], [])); said = M.record_line(7, H1, rec)
assert rec["how"] == "manager" and said.startswith("MANAGER-GATE: ") and "not an answer of the owner" in said, said
assert gate(q1) == "closed" and gate(q2) == "closed", "a card is up: only he answers"
M.card_put_up = lambda pr: True; assert gate() == "closed", "a card was put up for any head"; M.card_put_up = lambda pr: False
assert gate(head=H2) == "closed", "a new head needs a new decision"
assert gate(qo) == "closed", "another unanswered question to the owner still waits"
loc({ko: {"answer": "no", "final": True, "at": "2030-01-01T00:00:00Z"}}); assert gate(qo) == "closed", "his 'no' on the task wins"
loc({})
for k, v in (("sw", None), ("head", H2), ("files", None), ("files", F("CLAUDE.md")), ("files", F(".claude/hooks/guard.py")), ("labels", [{"name": "no-automerge"}]), ("rej", "rejected"),
             ("review", False), ("issue", None), ("issue", ["owner-merge"]), ("issue", ["keep-owner"]), ("issue", [M.TASK_GATE])):
    old, STATE[k] = STATE[k], v; assert gate() == "closed", (k, v); STATE[k] = old
def boom(*a, **k): raise OSError("x")
g, R.gh = R.gh, boom; assert gate() == "closed", "a failed read"; R.gh = g
assert gate() == "open" and len(list((Path(R.RUNS) / "manager_approved").iterdir())) == 1, "one private note per head"

# 5. his card waits for the manager at most WAIT_S, and only for a PR the manager may take
(D / f"7-{H1}.json").unlink(); now = time.time(); ask = Path(R.RUNS) / "manager_ask.json"
hold = lambda dt=0, head=H1: A.holds_card(7, head, [5], now + dt)
STATE["files"] = F(".claude/hooks/guard.py"); assert not hold() and not ask.exists(), "the guard is his: the card goes up at once"
STATE["files"] = F(ASK); assert hold() and hold(A.WAIT_S - 1) and not hold(A.WAIT_S + 1), "then the card goes up, also with no manager"
assert json.loads(ask.read_text())[f"7:{H1}"]["kind"] == "tool-fix"
put({**GOOD, "decision": "ask"}); assert not hold(1) and gate() == "closed", "the manager is not sure: his card now"
STATE["sw"] = None; assert not hold(1); STATE["sw"] = SW; ask.write_text("broken"); (D / f"7-{H1}.json").unlink(); assert not hold(1), "unreadable = his card"
A.switch = real_switch; A.SWITCH = T / "missing"; put(); assert gate() == "closed" and not hold(), "off by default"

# 6. a long path of the PR's own file is no key; a key beside it still is
B, MIG = "tools/runner/test_d1_budget.py", "tools/console/migrations/0024_events_day_of_the_console.sql"
own = lambda l, *fs: approver.needs_owner(F(B, *fs), (), line(B, l))
assert own('+m = "console/migrations/0024_events_day_of_the_console.sql"', MIG) == "" and own('+m = "console/migrations/0024_events_day_of_the_console.sql"')
assert own('+m = "console/migrations/0024_events_day_of_the_console.sql"; k = "abcdefghij0123456789abcdefghij0123456789"', MIG)
print("test_manager_answer OK")
