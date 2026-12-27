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
SW = {"uid": ME, "kinds": ("game",), "daily_max": 2}
GOOD = {"pr": 7, "head": H1, "kind": "game", "decision": "approve", "why": "small fix, tests green"}
def put(d=GOOD, name=f"7-{H1}.json", mode=0o644):
    p = D / name; p.unlink(missing_ok=True); p.write_text(d if isinstance(d, str) else json.dumps(d), encoding="utf-8"); p.chmod(mode); return p
ok = lambda head=H1, sw=SW, **k: bool(A.decision(7, head, sw, D, **k))

# 1. the decision file
p = put(); assert ok()
assert not ok(H2) and not ok("abc"), "another head"
assert not ok(sw={**SW, "uid": ME + 1}), "written by another user: a forged file"
assert not ok(sw={**SW, "kinds": ("text",)}), "a kind the owner did not pick"
assert not ok(now=time.time() + 3 * 86400) and not ok(now=time.time() - 3600), "too old, or from the future"
for bad in ({**GOOD, "decision": "reject"}, {**GOOD, "pr": 8}, {**GOOD, "head": H2}, {**GOOD, "why": " "}, "not json", "[]", " " * 5000): put(bad); assert not ok(), bad
put(mode=0o666); assert not ok(), "others can write it"
p = put(); os.link(p, T / "other"); assert not ok(), "a second name"
p.unlink(); p.symlink_to(T / "other"); assert not ok(), "a link"
p.unlink(); os.mkfifo(p); assert not ok(), "a pipe never blocks the read"
p.unlink(); assert not ok(), "no file"
# the daily cap: the first two of the day count
t = time.time() // 86400 * 86400 + 100
for i, n in enumerate((f"1-{H1}.json", f"2-{H1}.json", f"7-{H1}.json")): os.utime(put(name=n), (t + i, t + i))
assert not ok(now=t + 10), "the third of the day waits for the owner"
assert ok(sw={**SW, "daily_max": 3}, now=t + 10)
for f in D.iterdir(): f.unlink()

# 2. the switch: off without a file of root, and never for root or the factory's own user
S = T / "switch.json"; ON = {"enabled": True, "user": "mgr", "kinds": ["game"], "daily_max": 2}
class P: pw_uid = ME + 1
def user(n):
    if n != "mgr": raise KeyError(n)
    return P
A.pwd = type("pwd", (), {"getpwnam": staticmethod(user)})
sw = lambda d: (S.write_text(json.dumps(d)), S.chmod(0o644), A.switch(S, root=ME))[2]
assert A.switch(T / "none", root=ME) is None and sw(ON) == {"uid": ME + 1, "kinds": ("game",), "daily_max": 2}
assert A.switch(S, root=ME + 7) is None, "a switch file that root did not write"
for bad in ({"enabled": False}, {"enabled": "yes"}, {"kinds": []}, {"kinds": ["all"]}, {"kinds": "game"}, {"daily_max": 0}, {"daily_max": True}, {"user": "nobody-here"}, {"user": None}): assert sw({**ON, **bad}) is None, bad
P.pw_uid = ME; assert sw(ON) is None, "the factory's own user proves nothing"
if ME: assert A.switch(A.SWITCH) is None or A.SWITCH.exists()

# 3. which PRs: the owner's list, the merge system and deletes are never the manager's
F = lambda *ps, **k: [{"path": p, "status": "modified", **k} for p in ps]
assert A.kind_of(F("oren2/talents.js")) == "game" and A.kind_of(F("docs/a.md")) == "text" and A.kind_of(F("tools/board_line.py", "oren2/talents.js")) == "code"
for bad in (F(".claude/hooks/guard.py"), F("CLAUDE.md"), F("tools/runner/trust.py"), F("tools/runner/merge_ok.py"), F("tools/runner/manager_answer.py"), F("tools/runner/merge_rules.py"),
            F("tools/runner/login_watch.py"), F("oren2/talents.js", "CLAUDE.md"), F("oren2/a.js", status="removed"), F("oren2/a.js", previous="CLAUDE.md"), [], None): assert A.kind_of(bad) == "", bad
for l in ("owner-merge", "keep-owner"): assert A.kind_of(F("oren2/talents.js"), [{"name": l}]) == "", l

# 4. the merge gate, through the real owner_q and merge_ok
OQ.CHAT_STATE, OQ.STANDING_STATE = T / "chat.json", T / "standing.json"
loc = lambda d: OQ.CHAT_STATE.write_text(json.dumps(d), encoding="utf-8"); loc({})
def card(pr, head):
    t_ = M.question(pr, head, "t", "PASS", "o/r"); k = OQ.key_of("#5", t_)
    return k, {"body": OQ.body(k, "#5", t_, gates=(5,)), "author": {"login": "igalgerman"}}
(k1, q1), (k2, q2) = card(7, H1), card(7, H2)
ko = OQ.key_of("#5", "Other question?"); qo = {"body": OQ.body(ko, "#5", "Other question?", gates=(5,)), "author": {"login": "igalgerman"}}
real_switch, STATE = A.switch, {"head": H1, "files": F("oren2/talents.js"), "labels": [{"name": "no-automerge"}], "rej": "", "sw": SW}
A.DIR = D; A.switch = lambda: STATE["sw"]
R.gh = lambda *a, **k: (0, json.dumps({"headRefOid": STATE["head"], "labels": STATE["labels"]}))
R._approver_files = lambda pr, log=None: (STATE["files"], {}); R.approver_head_rejected_why = lambda *a, **k: STATE["rej"]
def gate(*qs, head=H1): 
    got = M.gate_state(7, head, [5], read=lambda n: ([], list(qs))); assert M.standing_state(7, head, [5], read=lambda n: ([], list(qs))) == got; return got
assert gate(q1) == "closed", "no decision: the card waits for the owner"
put(); assert gate(q1) == "open", "the manager approved this head"
assert OQ.verdict(5, [], [q1], {}, yes_only=True) != "open" and OQ.merge_state(5, [], [q1], {}) != "open", "never the owner's yes: `--yes` gates stay closed"
assert gate() == "closed", "no card for the head"
assert gate(q2, head=H2) == "closed", "a new head needs a new decision"
assert gate(q1, qo) == "closed", "another unanswered question to the owner still waits"
loc({k1: {"answer": M.LATER, "final": True, "at": "2030-01-01T00:00:00Z"}}); assert gate(q1) == "closed", "the owner's 'not now' wins"
loc({ko: {"answer": "no", "final": True, "at": "2030-01-01T00:00:00Z"}}); assert gate(q1, qo) == "closed", "his 'no' elsewhere on the task wins"
loc({})
for k, v in (("sw", None), ("head", H2), ("files", None), ("files", F("CLAUDE.md")), ("files", F("docs/a.md")), ("labels", [{"name": "owner-merge"}]), ("rej", "rejected")):
    old, STATE[k] = STATE[k], v; assert gate(q1) == "closed", (k, v); STATE[k] = old
def boom(*a, **k): raise OSError("x")
g, R.gh = R.gh, boom; assert gate(q1) == "closed", "a failed read"; R.gh = g
assert gate(q1) == "open" and len(list((Path(R.RUNS) / "manager_approved").iterdir())) == 1, "one private note per head"
A.switch = real_switch; A.SWITCH = T / "missing"; assert gate(q1) == "closed", "off by default"
print("test_manager_answer OK")
