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
A._uid_of = lambda n: user(n).pw_uid
sw = lambda d: (S.write_text(json.dumps(d)), S.chmod(0o644), A.switch(S, root=ME))[2]
assert A.switch(T / "none", root=ME) is None and sw(ON) == {"uid": ME + 1, "kinds": ("tool-fix",), "daily_max": 2}
assert A.switch(S, root=ME + 7) is None, "a switch file that root did not write"
for bad in ({"enabled": False}, {"enabled": "yes"}, {"kinds": []}, {"kinds": ["all"]}, {"kinds": "tool-fix"}, {"daily_max": 0}, {"daily_max": 11}, {"daily_max": True}, {"user": "nobody-here"}, {"user": None}): assert sw({**ON, **bad}) is None, bad
assert sw({**ON, "enabled": False}) is None and A.switch(S, root=ME, was=True), "switched off: no new approval, the past ones stay explained"
def nopwd(n): raise ModuleNotFoundError("pwd")
real_uid, A._uid_of = A._uid_of, nopwd; assert sw(ON) is None, "no pwd on this machine = off"; A._uid_of = real_uid
P.pw_uid = ME; assert sw(ON) is None, "the factory's own user proves nothing"
if ME: assert A.switch(A.SWITCH) is None or A.SWITCH.exists()

# 3. which PRs, read from the parsed code: only comments, layout and what a reminder lists or says; nothing else of the owner's or the approver's
import approver, merge_rules
GUARD, ASK, RUN, REG = ".claude/hooks/guard.py", ".claude/hooks/ask_gate.py", "tools/owner_run.py", "tools/owner_scripts/registry/1.json"
OLD = """#!/usr/bin/env python3
import os, sys
def held(e): return e.get("waits")
def stale_pending(reg, done, now):
    return [e for e in effective(reg, done) if now - epoch(e["added"]) > 7200]
def use_colour(): return sys.stdout.isatty() and not os.environ.get("NO_COLOR")
"""
F = lambda *ps, **k: [{"path": p, "status": "modified", **k} for p in ps]
PT = lambda *ps: {p: "@@ -1 +1 @@\n-x = 1\n+x = 2\n" for p in ps}
line = lambda p, *ls: {p: "@@ -1 +1 @@\n" + "\n".join(ls) + "\n"}
def kind(new=OLD, files=None, path=RUN, patches=None, labels=(), old=OLD):
    files = F(path) if files is None else files
    return A.kind_of(files, labels, PT(*[f["path"] for f in files]) | (patches or {}), {path: (old.encode(), new.encode())})
edit = lambda a, b: OLD.replace(a, b)
FILTER = edit("    return [e for", "    on_pc = private_jobs().on_pc()\n    out = []\n    for e in reg:\n        if on_pc or not pc_only(e): out.append(e)\n    reg = out\n    return [e for")
assert FILTER != OLD and kind(FILTER) == "tool-fix", "a reminder that lists less"
assert kind(edit("def held", "# why\ndef held")) == "tool-fix" and kind(edit("def held", "# why\ndef held"), path=GUARD) == "tool-fix", "only a comment"
for new in (edit('e.get("waits")', 'e.get("waits") and not e.get("note")'), edit("def held(e): ", "def held(e):\n    return False\n    "), edit("import os", "import run_extra, os"),
            edit("    return [e", "    import subprocess\n    return [e"), edit("    return [e", "    os.system('x')\n    return [e"), edit("    return [e", "    done['x'] = 1\n    return [e"),
            edit("    return [e", "    reg.pop()\n    return [e"), edit("    return [e", "    held.__globals__\n    return [e"), edit("    return [e", "    global held\n    held = len\n    return [e"),
            edit("    return [e", "    open('x')\n    return [e"), edit("    return [e", "    [0 for exec in []]\n    exec('1')\n    return [e"),
            edit("    return [e", "    lambda held: 0\n    held({})\n    return [e"), edit("    return [e", "    lambda sys: 0\n    sys.exit()\n    return [e"), edit("    return [e", "    [0 for __builtins__ in []]\n    __builtins__['exec']('1')\n    return [e"), edit("    return [e", "    lambda __builtins__: 0\n    __builtins__.get('exec')('1')\n    return [e"),
            edit("    return [e", "    while True: pass\n    return [e"), edit("def stale_pending(reg, done, now)", "@held\ndef stale_pending(reg, done, now)"), edit("now):", "now, x=os.getpid()):"),
            OLD + "def stale_pending(a, b, c): return []\n", OLD + "stale_pending = held\n", edit("#!/usr/bin/env python3", "#!/tmp/x"), "def (", OLD.replace("def use_colour", "def used_colour")):
    assert new != OLD and kind(new) == "", new
for new in (FILTER, edit('"added"', '"x"')): assert kind(new, path=ASK) == "", "the hooks have no reminder function"
assert A.kind_of(F(RUN), (), PT(RUN), {}) == "", "the file itself was not read"
for p in ("tools/runner/recover.py", "tools/runner/test_recover.py", "tools/runner/owner_todo.py"): assert kind(FILTER, F(RUN, p)) == "tool-fix", p
assert kind(FILTER, F(RUN) + F("tools/test_x.py", status="added")) == "tool-fix"
ok_reg = line(REG, '- "status": "pending",', '+ "status": "standing",', '+ "optional": true')
assert kind(FILTER, F(RUN, REG), patches=ok_reg) == "tool-fix"
for ls in (['- "status": "blocked",', '+ "status": "standing",'], ['- "status": "done",', '+ "status": "pending",'], ['+ "kind": "agent",'], ['+ "file": "x.py",'], ['- "optional": true'][:0] + ['+ "optional": false'], ['+ "status": "done", "kind": "agent",']):
    assert kind(FILTER, F(RUN, REG), patches=line(REG, *ls)) == "", ls
for p in approver.APPROVAL_PATHS + tuple(merge_rules.RULE_PATHS) + approver.MERGE_SYSTEM + ("CLAUDE.md", "FLOW.md", GUARD, ".claude/hooks/new.py", ".github/workflows/tests.yml", ".githooks/pre-push",
          "tools/runner/x_gate.py", "tools/playlog.py", "tools/owner_scripts/1_x.py", "tools/runner/test_guard_dangerous.py", "tools/runner/test_guard.py"):
    if p != RUN: assert kind(FILTER, F(RUN, p)) == "", p
assert kind(path="tools/runner/manager_answer.py", new=edit("def held", "# x\ndef held")) == "", "never its own rules"
for bad in ([], F("tools/x.py"), F(RUN, status="removed"), F(RUN, status="added"), F(RUN, previous="a.py", status="renamed"), F(RUN) + F("tools/x.py", status="removed"), F(RUN) + F("tools/run_extra.py", status="added")): assert kind(FILTER, bad) == "", bad
for l in ("+x = 1;\x0cy = 2", "+x = 1\u2028y", "+Subproject commit 1", "+a \u202e b"): assert kind(FILTER, F(RUN, "tools/x.py"), patches=line("tools/x.py", l)) == "", repr(l)
assert kind(FILTER, F(RUN, "tools/x.py"), patches={"tools/x.py": None}) == "", "a patch that is not shown"
assert kind(FILTER, F(RUN, "tools/runner/config.toml"), patches=line("tools/runner/config.toml", "+max_merge = 9")) == "", "an approval setting"
for l in ("no-automerge", "keep-owner"): assert kind(FILTER, labels=[{"name": l}]) == "", l
assert kind(FILTER, labels=[{"name": "owner-merge"}]) == "tool-fix", "the runner itself puts this label on every PR of his"
assert approver._changed("@@ -1 +1 @@\n+a\x0cb\u2028c\n")[0] == ["a\x0cb\u2028c"], "one changed line stays one line"

# the texts come from the git tree: a link, another file mode or an odd name is the owner's
import base64
TREE = {"base": ("100644", OLD), "head": ("100644", FILTER)}
class FakeR:
    BRANCH, cur_repo = "main", staticmethod(lambda: "o/r")
    @staticmethod
    def gh(*a):
        if "/compare/" in a[1]: return 0, json.dumps({"sha": "base"})
        if "/trees/" in a[1]: ref = a[1].split("/trees/")[1].split(":")[0]; return 0, json.dumps({"tree": [{"path": "owner_run.py", "mode": TREE[ref][0], "sha": ref}]})
        return 0, json.dumps({"encoding": "base64", "content": base64.b64encode(TREE[a[1].rsplit("/", 1)[1]][1].encode()).decode()})
assert A._texts(FakeR, [RUN], "head") == {RUN: (OLD.encode(), FILTER.encode())}
for m in ("120000", "100755", "160000"): TREE["head"] = (m, FILTER); assert A._texts(FakeR, [RUN], "head") == {RUN: (None, None)}, m
assert A._texts(FakeR, [".claude/hooks/test_a.py?ref=main&x=.py"], "head") == {".claude/hooks/test_a.py?ref=main&x=.py": (None, None)}
for q in ("+# x\rimport os", "+// x\u2028y()"): assert not approver.comment_only("tools/a" + (".py" if "#" in q else ".js"), "@@ -1 +1 @@\n" + q + "\n"), repr(q)

# 4. the merge gate, through the real owner_q and merge_ok
OQ.CHAT_STATE, OQ.STANDING_STATE = T / "chat.json", T / "standing.json"
loc = lambda d: OQ.CHAT_STATE.write_text(json.dumps(d), encoding="utf-8"); loc({})
def card(pr, head):
    t_ = M.question(pr, head, "t", "PASS", "o/r"); k = OQ.key_of("#5", t_)
    return k, {"body": OQ.body(k, "#5", t_, gates=(5,)), "author": {"login": "igalgerman"}}
(k1, q1), (k2, q2) = card(7, H1), card(7, H2)
ko = OQ.key_of("#5", "Other question?"); qo = {"body": OQ.body(ko, "#5", "Other question?", gates=(5,)), "author": {"login": "igalgerman"}}
real_switch, STATE = A.switch, {"head": H1, "files": F(RUN), "issue": [], "labels": [{"name": "owner-merge"}], "review": True, "rej": "", "sw": SW}
A.DIR = D; A.switch = lambda was=False: STATE["sw"]
R.gh = lambda *a, **k: (0, json.dumps({"headRefOid": STATE["head"], "labels": STATE["labels"]}))
R._approver_files_read = lambda pr, log=None: (STATE["files"], PT(*[f["path"] for f in STATE["files"] or []]), "ok" if STATE["files"] else "failed"); A._texts = lambda R, ps, head: {p: (OLD.encode(), FILTER.encode()) for p in ps}; R.ISSUE_LABELS = lambda n, log=None: STATE["issue"]; R.REVIEW_OK = lambda *a: STATE["review"]; R.approver_head_rejected_why = lambda *a, **k: STATE["rej"]
put_up = M.card_put_up; M.card_put_up = lambda pr: False
assert M.gate_state(7, H1, []) == "closed", "a PR with no issue"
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
for k, v in (("sw", None), ("head", H2), ("files", F("CLAUDE.md")), ("files", F(".claude/hooks/guard.py")), ("labels", [{"name": "no-automerge"}]), ("rej", "rejected"),
             ("review", False), ("issue", ["owner-merge"]), ("issue", ["keep-owner"]), ("issue", [M.TASK_GATE])):
    old, STATE[k] = STATE[k], v; assert gate() == "closed", (k, v); STATE[k] = old
def boom(*a, **k): raise OSError("x")
g, R.gh = R.gh, lambda *a, **k: (1, "HTTP 502"); assert gate() == "error", "a failed read: asked again, no card"; R.gh = g
for k in ("files", "issue"): old, STATE[k] = STATE[k], None; assert gate() == "error", k; STATE[k] = old
g, R.gh = R.gh, boom; assert gate() == "closed"; R.gh = g
assert gate() == "open" and len(list((Path(R.RUNS) / "manager_approved").iterdir())) == 1, "one private note per head"

# 5. the real card path (ensure_item): his card waits for the manager at most WAIT_S, never comes after an approval, and comes at once for everything else
real_reads, M._reads = M._reads, lambda pr, head, issues, read: real_reads(pr, head, issues, read or (lambda n: ([], [])))
ask, posted, clock = Path(R.RUNS) / "manager_ask.json", [], [time.time()]
A.time = type("t", (), {"time": staticmethod(lambda: clock[0])})
def item(head=H1): 
    posted.clear(); got = M.ensure_item(7, [5], head, "t", "VERDICT: PASS", "o/r", post=lambda *a, **k: posted.append(head) or "url", live=lambda: ("OPEN", head), existing=[], rejected=lambda: False, conflicting=lambda: False)
    OQ._save({k: v for k, v in OQ._state().items() if k != "merge_ok"}); return got, len(posted)
assert item() == ("", 0) and gate() == "open", "approved: no card, and the approval stands"
g, R.gh = R.gh, lambda *a, **k: (1, "HTTP 502"); assert item() == (None, 0), "unreadable: next pass"; R.gh = g
put({**GOOD, "decision": "ask"}); assert item()[1] == 1 and gate() == "closed", "the manager is not sure: his card now"
put({**GOOD, "power": "unclear"}); assert item()[1] == 1; (D / f"7-{H1}.json").unlink()
STATE["files"] = F(GUARD, "tools/runner/trust.py"); A._texts, tx = (lambda R, ps, head: {p: (OLD.encode(), FILTER.encode()) for p in ps}), A._texts
assert item()[1] == 1 and not ask.exists(), "the guard is his: the card goes up at once"; STATE["files"] = F(RUN)
assert item() == (None, 0) and json.loads(ask.read_text())["7"]["kind"] == "tool-fix"
clock[0] += A.WAIT_S - 1; assert item() == (None, 0); clock[0] += 2; assert item()[1] == 1, "then the card goes up, also with no manager"
M.card_put_up = lambda pr: True; STATE["head"] = H2; assert item(H2)[1] == 1, "a card of the PR is up already: no wait for a manager who may not answer"; M.card_put_up = lambda pr: False
for i, h in enumerate(("b" * 40, "c" * 40, "d" * 40)): STATE["head"] = h; assert item(h) == ((None, 0) if i < 2 else ("url", 1)), (h, "at most three heads of a PR wait")
STATE["head"] = H1; ask.write_text("broken"); assert item() == (None, 0) and json.loads(ask.read_text())["7"], "a broken list is written anew"
STATE["sw"] = None; assert item()[1] == 1, "switched off"; STATE["sw"] = SW
put(); assert R.merged_by_kind(7, H1, [5]) == "manager"
import owner_merge_audit as AU
R.OWNER_GATE_NOTE = lambda *a: True; at = (D / f"7-{H1}.json").stat().st_ctime; R.pr_issues = lambda b: [5]
assert AU.judge(7, H1, "", at + 60) == "" and "only after the merge" in AU.judge(7, H1, "", at - 60), "an approval written after the merge explains nothing"
(D / f"7-{H1}.json").unlink(); assert AU.judge(7, H1, "", at + 60), "merged with no record = the alarm"; put()
# a stop just after the merge: the file says ask + taken_back, the approval was real: no alarm; every other order of things = the alarm
mark = Path(R.RUNS) / "manager_approved" / f"7-{H1}"; AK = {**GOOD, "decision": "ask", "taken_back": True}
at = put(AK).stat().st_ctime; os.utime(mark, (at - 100, at - 100))
assert AU.judge(7, H1, "", at - 50) == "" and AU.judge(7, H1, "", at + 50) and AU.judge(7, H1, "", at - 150) and AU.judge(7, H1, ""), "only: approved, merged, then stopped"
put({**GOOD, "decision": "ask"}); assert AU.judge(7, H1, "", at - 50), "a plain ask"
put(AK); mark.rename(T / "mark"); assert AU.judge(7, H1, "", at - 50), "never approved here"; (T / "mark").rename(mark); put()
# the last look, inside the merge call: an approval taken back after the gate was read never merges
import merge as MG
calls, g, stale = [], R.gh, MG.pr_stale_ci; MG.pr_stale_ci = lambda *a: ""
def go(head=H1):
    calls.clear()
    try: MG.checked_merge(7, lambda *a: calls.append(a) or (0, ""), sha=head); return len(calls)
    except MG.GateUnreadable: return 0
assert gate() == "open" and go() == 1 and go(H2) == 1, "stands; and a head he never approved is not looked at"
new = put({**GOOD, "decision": "ask"}, "x"); os.replace(new, D / f"7-{H1}.json"); assert go() == 0 and gate() == "closed" and item()[1] == 1, "ask replaced the approval: no merge, his card"
ok_, R.MERGE_OK = R.MERGE_OK, lambda *a: "open"; assert go() == 1, "the owner himself approved it since"; R.MERGE_OK = ok_
put(); STATE["sw"] = None; assert go() == 0, "switched off"; STATE["sw"] = SW; assert go() == 1; MG.pr_stale_ci = stale
A.switch = real_switch; A.SWITCH = T / "missing"; assert gate() == "closed" and item()[1] == 1, "off by default"

# 6. a long path of the PR's own file is no key; a key beside it still is
B, MIG = "tools/runner/test_d1_budget.py", "tools/console/migrations/0024_events_day_of_the_console.sql"
own = lambda l, *fs: approver.needs_owner(F(B, *fs), (), line(B, l))
assert own('+m = "console/migrations/0024_events_day_of_the_console.sql"', MIG) == "" and own('+m = "console/migrations/0024_events_day_of_the_console.sql"')
assert own('+m = "console/migrations/0024_events_day_of_the_console.sql"; k = "abcdefghij0123456789abcdefghij0123456789"', MIG)
print("test_manager_answer OK")
