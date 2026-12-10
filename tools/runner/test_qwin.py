"""#220/#368/#390 owner questions with fakes: page + phone push together (through an idle inbox/orchestrator), no duplicates, max 3, 2 h reminder, push result logged, answer relayed.
Run: python3 tools/runner/test_qwin.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import fakegh; fakegh.install()   # #1161: never the real gh
import json, re, sys, tempfile
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R
import owner_q as OQ
import qwin as QW

tmp = Path(tempfile.mkdtemp())
OQ.STATE, QW.STATE, QW.DIR = tmp / "owner_q.json", tmp / "qwin.json", tmp / "questions"
QW.log = lambda m: None

class FakeHerdr:
    """hc + herdr-app pin: terminals by name."""
    def __init__(self): self.t, self.calls, self.pins, self.sent, self.status, self.screen = {}, [], [], [], {}, {}
    def hc(self, *a, **kw):
        self.calls.append(a)
        if a[0] == "run":
            name = a[a.index("--name") + 1]; self.t[name] = {"name": name, "state": "live", "address": f"w{len(self.calls)}", "argv": a}
            return 0, "ok"
        if a[0] == "get": return 0, json.dumps(self.t.get(a[1], {}))
        if a[0] == "kill": (a[1] in self.t) and self.t[a[1]].update(state="done"); return 0, ""
        if a[0] == "rm": self.t.pop(a[1], None); return 0, ""
        if a[0] == "send": self.sent.append((a[1], a[2])); return 0, ""
        if a[0] == "read": return 0, self.screen.get(a[1], "")
        return 0, ""
    def run(self, cmd, **kw):
        if "terminal.pin" in cmd: self.pins.append((cmd[cmd.index("--terminal") + 1], cmd[-1]))
        return 0, ""
    def ts(self): return list(self.t.values()) + [{"name": n, "state": "live", "status": self.status.get(n, "idle")} for n in ("orchestrator", "inbox")]

h = FakeHerdr()
QW._hc, QW._run, QW._herdr_ok = h.hc, h.run, lambda: True

qs = [{"key": f"k{i}", "window": f"#{i}", "source": src, "text": f"שאלה {i}?", "url": f"u{i}"}
      for i, src in [(1, "issue-1"), (2, "review-2"), (3, "remote-3"), (4, "intake-4"), (5, "orchestrator")]]
qs[4]["window"] = "orchestrator"
opened = [dict(q) for q in qs]
OQ.open_list = lambda gh=None: [dict(q) for q in opened]
win = lambda: sorted(n for n, t in h.t.items() if t["state"] == "live" and n.startswith("question-"))

class FakeSpawn:
    """#368: ask.py started by qwin.tick itself (no LLM): records the command, hands back a pid."""
    def __init__(self): self.cmds, self.killed, self.live, self.envs = [], [], set(), []
    def spawn(self, cmd, out, err, env=None):
        self.cmds.append(cmd); self.envs.append(env); self.live.add(4000 + len(self.cmds)); return 4000 + len(self.cmds)
    def kill(self, pid): self.killed.append(pid); self.live.discard(pid)
    def alive(self, pid): return pid in self.live          # #894: the fake pid check
sp = FakeSpawn()
QW._spawn, QW._kill, QW._alive = sp.spawn, sp.kill, sp.alive
asked = lambda: [Path(c[c.index(QW.ASK) + 1]).stem for c in sp.cmds]

# #368/#390: the first tick writes the question page AND sends the phone push at the same moment (owner 26 Nov 20:15),
# through the long-lived idle inbox session (a freshly opened window is 'active' for Claude Code: push skipped)
h.status = {"inbox": "idle", "orchestrator": "idle"}
QW.tick(h.ts(), now=1000)
assert asked() == ["k1", "k2", "k3"], sp.cmds                                         # at most 3 at once, oldest first
c = sp.cmds[2]
assert c[0] == sys.executable and c[c.index(QW.ASK) + 2:] == ["--timeout-min", "1440"], c
d3 = json.loads((QW.DIR / "k3.json").read_text(encoding="utf-8"))
assert d3["questions"][0]["text"] == "שאלה 3?" and d3["questions"][0]["id"] == "a", d3
assert d3["questions"][0].get("free") or d3["questions"][0].get("other"), d3
assert QW.load()["k3"]["pid"] == 4003
assert not any(a[0] == "run" for a in h.calls), h.calls                               # #390: no question window is opened any more
pushes = [s for s in h.sent if "PushNotification" in s[1]]
assert [s[0] for s in pushes] == ["inbox", "orchestrator"], pushes                    # one push per idle session per tick
for s in pushes: assert "\n" not in s[1] and "\r" not in s[1], s                       # one line (#390)
m = pushes[0][1]
assert "owner-q:k1" in m and "שאלה 1?" in m and "qwin.py answer" not in m and "PUSH-RESULT" in m, m   # #803: no session records an answer
assert QW.load()["k1"]["via"] == "inbox" and QW.load()["k2"]["via"] == "orchestrator" and not QW.load()["k3"].get("via")
# a busy session gets nothing; k3 waits for the next tick with an idle session
h.status = {"inbox": "working", "orchestrator": "working"}; h.sent.clear()
(QW.DIR / "k3.log").write_text("http://127.0.0.1:5555/\n", encoding="utf-8")
QW.tick(h.ts(), now=1060)
assert QW.load()["k3"]["page"] == "http://127.0.0.1:5555/" and len(sp.cmds) == 3
assert not [s for s in h.sent if "PushNotification" in s[1]], h.sent
h.status = {"inbox": "done", "orchestrator": "working"}
QW.tick(h.ts(), now=1120)
assert [s[0] for s in h.sent if "owner-q:k3" in s[1]] == ["inbox"] and QW.load()["k3"]["via"] == "inbox", h.sent
QW.tick(h.ts(), now=1180); assert sum("owner-q:k3" in s[1] for s in h.sent) == 1        # pushed once
# options in the question text -> radio buttons (recommended first), still with 'other'
d = QW.page_data({"key": "x", "text": "איזה צבע? 1) ירוק (מומלץ) 2) כחול"})["questions"][0]
assert d["text"] == "איזה צבע?" and d["options"] == ["ירוק (מומלץ)", "כחול"] and d["other"], d
assert "1. ירוק" in QW.push_text({"text": "איזה צבע? 1) ירוק 2) כחול"})
# #699: one Hebrew line, options as buttons, details under 'עוד' (page)
lq = {"key": "d1", "text": "לשחרר את הגרסה? 1) כן 2) לא\nפירוט ארוך: הרבה הקשר כאן"}
d = QW.page_data(lq)["questions"][0]
assert d["text"] == "לשחרר את הגרסה?" and d["options"] == ["כן", "לא"] and "פירוט ארוך" in d["details"], d
import importlib.util as _iu
_sp = _iu.spec_from_file_location("ask_page", str(QW.ASK)); _am = _iu.module_from_spec(_sp); _sp.loader.exec_module(_am)
_h = _am.page(QW.page_data(lq))
assert "<summary>עוד</summary>" in _h and _h.index("לשחרר") < _h.index("<summary>"), "details collapsed after the line"
(QW.DIR / "d1.log").write_text("http://127.0.0.1:1/p\n", encoding="utf-8")
pt = QW.push_text(lq)
assert "פירוט ארוך" not in pt and "1. כן" in pt and "2. לא" in pt, pt
nf = QW.page_data({"key": "d2", "text": "מה לעשות?"})["questions"][0]
assert nf["text"] == "מה לעשות?" and nf.get("free") and "details" not in nf, nf          # no options: line + answer box
pm = QW.push_message({"key": "z", "text": "איזה צבע? 1) ירוק 2) כחול"})
assert "\n" not in pm and "1. ירוק" in pm and "2. כחול" in pm and "AskUserQuestion" in pm, pm   # never asked in the terminal (#310)
assert not re.search(r"#\d", pm.replace("#390", "")), pm                               # #368: no issue refs to go reading
# a second question of the same issue waits for the first one
assert QW.plan([qs[0], {**qs[0], "key": "k1b"}], [], {}, 0)[0] == [qs[0]]
# question 1 answered (elsewhere): ask.py stopped, the oldest waiting (#4) gets its page and its push
h.status = {"inbox": "idle", "orchestrator": "idle"}
opened.pop(0)
QW.tick(h.ts(), now=1300)
assert 4001 in sp.killed and asked()[-1] == "k4", (sp.killed, asked())
assert "k1" not in QW.load() and QW.load()["k4"]["via"] in ("inbox", "orchestrator")
QW.tick(h.ts(), now=1360); assert len(sp.cmds) == 4                             # the orchestrator question still waits (3 open)
# 2 h unanswered: one reminder through the same session, when it is idle
h.sent.clear()
QW.tick(h.ts(), now=1000 + 7200); QW.tick(h.ts(), now=1000 + 7300)
rem = [s for s in h.sent if s[1].startswith("WATCHDOG REMINDER")]
assert sorted((s[0], re.search(r"owner-q:(\w+)", s[1])[1]) for s in rem) == [("inbox", "k3"), ("orchestrator", "k2")], rem
assert all("PushNotification" in s[1] and "\n" not in s[1] for s in rem), rem
assert asked().count("k2") == 1
# #280 stuck.py's later re-push goes to the session that sent the first push (no question window any more)
import stuck as SK
SK.R.hc = lambda *a, **kw: (h.sent.append((a[1], a[2])), (0, ""))[1]
h.sent.clear()
assert SK.push({"key": "k3", "text": "שאלה 3?"}, "WATCHDOG REMINDER: 4 hours.") and h.sent[0][0] == "inbox", h.sent
assert "owner-q:k3" in h.sent[0][1] and "\n" not in h.sent[0][1], h.sent
assert not SK.push({"key": "nope", "text": "?"}, "x")                                # never pushed: the caller tells the orchestrator
SK.R.hc = R.hc
print("ok qwin page + phone push together")

# ---- answer relayed: issue + questions issue + orchestrator; a cloud worker gets it in its session ----
gh_calls, marked, remote_sent = [], [], []
QW._gh = lambda *a, **kw: (gh_calls.append(a), (0, json.dumps({"comments": [{"body": "Running in a cloud session: https://claude.ai/code/session_01ABC"}]})))[1]
OQ.mark_answered = lambda key, answer="", gh=None: (marked.append((key, answer)), True)[1]
QW._send_remote = lambda s, t: (remote_sent.append((s, t)), {"ok": True})[1]
h.sent.clear()
d = QW.answer("k3", "ירוק")
assert d == {"issue": True, "answered": True, "remote": True, "stopped": True}, d
assert 4003 in sp.killed                                                             # the chat won: ask.py (the page) is stopped
assert any(a[:3] == ("issue", "comment", "3") and "ירוק" in a[-1] for a in gh_calls), gh_calls
assert marked == [("k3", "ירוק")]
assert remote_sent and remote_sent[0][0] == "session_01ABC" and "ירוק" in remote_sent[0][1]
assert any(s[0] == "orchestrator" and "ירוק" in s[1] for s in h.sent), h.sent
# a local window's answer: the orchestrator relays it (no remote send)
remote_sent.clear(); h.sent.clear()
QW.answer("k2", "1")
assert not remote_sent and any(s[0] == "orchestrator" and "review-2" in s[1] for s in h.sent)
print("ok qwin answer relayed")

# #368: the page answered: tick reads <key>.answers.json itself and relays it (no LLM)
marked.clear(); h.sent.clear(); n_kill = len(sp.killed)
(QW.DIR / "k4.answers.json").write_text(json.dumps({"answers": {"a": "כחול"}}, ensure_ascii=False), encoding="utf-8")
QW.tick(h.ts(), now=9100)
assert marked == [("k4", "כחול")], marked
assert len(sp.killed) == n_kill
assert any(s[0] == "orchestrator" and "כחול" in s[1] for s in h.sent), h.sent
QW.tick(h.ts(), now=9160); assert marked == [("k4", "כחול")]                          # relayed once
print("ok qwin page answer read by python")

# owner_q keeps the asking window (source) for the relay
b = OQ.body("abcdef012345", "remote-7", "QUESTION: כן או לא?")
q = OQ.open_questions([{"body": b, "url": "u"}])[0]
assert q["window"] == "#7" and q["source"] == "remote-7" and QW.win_name(q) == "question-7", q
print("ok qwin source")

# #135: a runner-managed cloud issue (.runs/<n>/where = remote): the answer is NOT sent here; the runner resumes the session with it
(R.RUNS / "3").mkdir(parents=True, exist_ok=True); (R.RUNS / "3" / "where").write_text("remote")
remote_sent.clear(); h.sent.clear(); gh_calls.clear()
d = QW.answer("k3", "ירוק")
assert not remote_sent and d.get("remote") is None, (d, remote_sent)
assert any(a[:3] == ("issue", "comment", "3") and "OWNER ANSWER" in a[-1] for a in gh_calls)   # the issue comment the runner resumes from
assert any(s[0] == "orchestrator" and "resume" in s[1] for s in h.sent), h.sent
(R.RUNS / "3" / "where").unlink()
print("ok qwin runner-managed cloud answer")

# #630: an orchestrator question that gates #64: the answer record is written on #64 too (so `owner_q.py gate #64` opens)
opened.append({"key": "6"*12, "window": "orchestrator", "source": "orchestrator", "text": "עיצוב?", "url": "u6", "gates": [64]})
gh_calls.clear()
d = QW.answer("6"*12, "approve")
assert d.get("gates") == {64: True}, d
assert any(a[:3] == ("issue", "comment", "64") and OQ.record_answer(a[-1]) == ("6"*12, "approve") for a in gh_calls), gh_calls
print("ok qwin #630 answer recorded on the gated issue")

# #897: the App is rate limited: the answer record and the ANSWERED line are queued (never posted under another login),
# the question is answered-queued (no second ask), and the next flush posts them
KEY7 = "7" * 12
opened.append({"key": KEY7, "window": "#677", "source": "issue-677", "text": "שער?", "url": "u7", "gates": []})
sent_as = []
limited = [True]
def app_gh(*a, **kw):
    sent_as.append(a)
    return (1, "API rate limit exceeded") if limited[0] and a[:2] == ("issue", "comment") else (0, "")
QW._gh = app_gh
OQ._save({"issue": 205, "posted": []})
d = QW.answer(KEY7, "yes")
assert d.get("issue") is False and KEY7 in OQ.queued_keys(), (d, OQ._state())      # the record is queued, not posted
limited[0] = False
OQ.flush_pending(app_gh)
assert OQ._state()["pending_answers"] == [] and any(a[:3] == ("issue", "comment", "677") and OQ.record_answer(a[-1]) == (KEY7, "yes") for a in sent_as), sent_as
print("ok qwin #897 App rate limited: answer queued, then posted by the flush")

# #390: the push's result is checked on the pushing session's screen and logged once: Claude Code's 'Not sent' (or the
# session's own PUSH-RESULT line) -> watchdog.log says so ok -> logged too
logged = []
QW.log = logged.append
h4 = FakeHerdr(); QW._hc, QW._run = h4.hc, h4.run
st = {"n1": {"name": "question-1", "since": 0, "via": "inbox", "pushed": 0},
      "n2": {"name": "question-2", "since": 0, "via": "orchestrator", "pushed": 0},
      "n3": {"name": "question-3", "since": 0, "via": "inbox", "pushed": 0}}
h4.screen = {"inbox": "old: PushNotification Not sent because you're active\n> PHONE PUSH (owner-q:n1, #390) ...\n"
                      "PushNotification\n  Not sent because you're active in this terminal.\nPUSH-RESULT n1 failed active\n"
                      "> PHONE PUSH (owner-q:n3, #390) ...\nPushNotification\nPUSH-RESULT n3 ok\n",
             "orchestrator": "> PHONE PUSH (owner-q:n2, #390) ... write PUSH-RESULT <key> ok or PUSH-RESULT <key> failed <reason>\n"}
QW.check_pushes(st, now=60); QW.check_pushes(st, now=120)
assert st["n1"]["not_sent"] and not st["n3"].get("not_sent") and st["n3"]["push_ok"], st
assert len([l for l in logged if "n1" in l or "question-1" in l]) == 1 and "console card" in logged[0] and "not sent" in logged[0].lower(), logged
assert any("question-3" in l and "sent" in l for l in logged), logged
assert not st["n2"].get("not_sent") and not st["n2"].get("push_ok")                 # its own request text is not a result
QW.check_pushes(st, now=QW.RESULT_S + 10)                                            # no result line in 10 min: said once
assert st["n2"]["no_result"] and sum("question-2" in l for l in logged) == 1, logged
QW.check_pushes(st, now=QW.RESULT_S + 70); assert sum("question-2" in l for l in logged) == 1
print("ok qwin push result logged")

# #390: no idle session for 10 min -> logged once (the page still has the question); then the push goes when one is idle
logged.clear()
h5 = FakeHerdr(); h5.status = {"inbox": "working", "orchestrator": "blocked"}; QW._hc, QW._run = h5.hc, h5.run
QW.STATE = tmp / "qwin5.json"
opened[:] = [{"key": "w1", "window": "#9", "source": "issue-9", "text": "צבע כפתור?", "url": "u"}]
for k in range(12): QW.tick(h5.ts(), now=20000 + 60 * k)
assert not h5.sent and sum("no idle session" in l for l in logged) == 1, (h5.sent, logged)
h5.status["inbox"] = "idle"; QW.tick(h5.ts(), now=21000)
assert [s[0] for s in h5.sent] == ["inbox"] and "צבע כפתור?" in h5.sent[0][1], h5.sent
QW.log = lambda m: None
print("ok qwin waits for an idle session")

# #390: question windows are no longer used: every live question-* window (old ones too) is unpinned and closed
h3 = FakeHerdr()
QW._hc, QW._run = h3.hc, h3.run
QW.STATE = tmp / "qwin3.json"
h3.t["question-cb326d"] = {"name": "question-cb326d", "state": "live", "address": "wx"}
h3.t["question-7"] = {"name": "question-7", "state": "live", "address": "wy"}
QW.save({"k7": {"name": "question-7", "since": 40000, "via": "inbox"}})
opened[:] = [{"key": "k7", "window": "#7", "source": "issue-7", "text": "?", "url": "u"}]
QW.tick(h3.ts(), now=40060)
assert "question-cb326d" not in h3.t and ("wx", "false") in h3.pins and "question-7" not in h3.t, h3.t
assert "k7" in QW.load()                                                             # its question is still open
print("ok qwin leftovers closed")

# #896 Telegram is removed: no message channel records an answer or is called by qwin; the page + phone push still work.
import threading, http.server
logged = []; QW.log = logged.append
h6 = FakeHerdr(); h6.status = {"inbox": "working", "orchestrator": "working"}; QW._hc, QW._run = h6.hc, h6.run
QW.STATE = tmp / "qwin6.json"
marked.clear(); n_kill = len(sp.killed)
opened[:] = [{"key": "t1", "window": "#21", "source": "issue-21", "text": "איזה צבע? 1) ירוק 2) כחול", "url": "u"},
             {"key": "t2", "window": "#22", "source": "issue-22", "text": "שם לדמות?", "url": "u"}]
QW.tick(h6.ts(), now=50000)
assert asked()[-2:] == ["t1", "t2"], asked()                                              # both get their page
assert not any("tg" in e or "tg_at" in e for e in QW.load().values()), QW.load()          # no Telegram state in an entry
# the PC page answers one; the other stays open; nothing else records an answer
(QW.DIR / "t2.answers.json").write_text(json.dumps({"answers": {"a": "בּוֹבּוֹ"}}, ensure_ascii=False), encoding="utf-8")
QW.tick(h6.ts(), now=50240)
assert marked[-1] == ("t2", "בּוֹבּוֹ") and len(marked) == 1 and not QW.load()["t1"].get("answered"), marked
assert not any("telegram" in l.lower() for l in logged), logged
print("ok qwin #896 no telegram state, page answers still work")

# #696 an alert note (ai-observer) is a NOTICE: no page, no push, no waiting. A real question still gets its page with option buttons.
QW.STATE = tmp / "qwin10.json"; sp.cmds.clear(); h6.sent.clear()
alert = "התראה: המשימה השעתית לא רצה.\nהתחבר מחדש ל-claude.ai/code ואז Scheduled, ההמשך ממשיך בינתיים."
h6.status = {"inbox": "idle", "orchestrator": "idle"}
opened[:] = [{"key": "a1", "window": "ai-observer-5", "source": "ai-observer-5", "text": alert, "url": "u"},
             {"key": "q1", "window": "#41", "source": "issue-41", "text": "איזה צבע? 1) ירוק 2) כחול", "url": "u"}]
QW.tick(h6.ts(), now=100000)
assert asked() == ["q1"], asked()                                                        # no page for the alert
assert not any("owner-q:a1" in s[1] for s in h6.sent), h6.sent                           # no phone push for it either
qd = json.loads((QW.DIR / "q1.json").read_text(encoding="utf-8"))["questions"][0]
assert qd["options"] == ["ירוק", "כחול"], qd                                              # real question: option buttons on the page
# a notice never fills the 3 page slots
opened[:] += [{"key": f"z{i}", "window": f"#5{i}", "source": f"issue-5{i}", "text": f"שאלה {i}?", "url": "u"} for i in range(3)]
QW.tick(h6.ts(), now=100120); assert {"z0", "z1"} <= set(asked()), asked()
print("ok qwin #696 alert is a notice, question has buttons")

R.CFG["console_answers"] = False                                  # #971: the card safeguard is tested apart; here the #803 rules
pushes = []; QW.OP.send = lambda t, silent=False: pushes.append(t) or 1; sent = lambda: [{"text": t} for t in pushes]   # #896: owner pushes (console notice / phone), never Telegram
# #803 the third channel: the chat with the inspector. is_inspector (pure), chat-answer refusals, the bot record, the owner push
# in force at once (#1360), late `בטל` = plain text, retry of a missing marker, a page answer that wins.
INS = {"name": "inspector", "state": "live", "cwd": "C:/work/Oren_study", "foreground": {"argv": ["claude", "--remote-control", "oren-inspector"], "pid": 10}}
other = {"name": "worker", "state": "live", "cwd": "C:/work/Oren_study/a", "foreground": {"argv": ["claude"], "pid": 20}}
D = "C:/work/Oren_study"
ok_i = lambda chain, ts, d=D: QW.is_inspector(chain, ts, d)
assert ok_i([5, 10, 1], [INS, other])
assert not ok_i([5, 20, 1], [INS, other])                                         # another terminal's claude
assert not ok_i([10], [other])                                                    # no inspector
assert not ok_i([10], [INS, {**INS, "name": "inspector", "foreground": {**INS["foreground"], "pid": 11}}])   # two inspectors
assert not ok_i([10], [{**INS, "foreground": {"argv": ["claude"], "pid": 10}, "name": "inspector"}])         # no --remote-control oren-inspector
assert not ok_i([10], [{**INS, "foreground": {"argv": ["python", "--remote-control", "oren-inspector"], "pid": 10}}])   # not claude
assert not ok_i([10], [{**INS, "cwd": "C:/work/other"}])                          # wrong cwd
assert not ok_i([10], None) and not ok_i([10], [])                                # herdr unreadable
# #907 walk_chain over a fake process table {pid: {ppid, ctime}}: the inspector's claude is pid 10 (INS), another session's is 20
def table(rows): return lambda pid: rows.get(pid)
pids = lambda rows, start=1: [p for p, _ in QW.walk_chain(start, table(rows))]
plain = {1: {"ppid": 2, "ctime": 900}, 2: {"ppid": 3, "ctime": 800}, 3: {"ppid": 10, "ctime": 700}, 10: {"ppid": 99, "ctime": 100}, 99: {"ppid": 0, "ctime": 50}}
assert pids(plain) == [1, 2, 3, 10, 99] and ok_i(pids(plain), [INS, other])
# a shell that Git Bash replaced (exited, still held by its parent): it is in the table, so the walk goes on to claude
helper = {1: {"ppid": 2, "ctime": 900}, 2: {"ppid": 3, "ctime": 890}, 3: {"ppid": 4, "ctime": 880, "alive": False},
          4: {"ppid": 5, "ctime": 870}, 5: {"ppid": 10, "ctime": 860}, 10: {"ppid": 99, "ctime": 100}}
assert 10 in pids(helper) and ok_i(pids(helper), [INS, other])
# a parent that cannot be opened (gone): the walk ends there, the pid is never in the chain -> refused
dead = {1: {"ppid": 2, "ctime": 900}, 2: {"ppid": 10, "ctime": 800}, 9: {"ppid": 10, "ctime": 700}}
assert pids(dead) == [1, 2] and not ok_i(pids(dead), [INS, other])
# a reused pid: the recorded parent pid now belongs to a process created AFTER the child -> the walk stops before it
reuse = {1: {"ppid": 2, "ctime": 900}, 2: {"ppid": 10, "ctime": 800}, 10: {"ppid": 99, "ctime": 850}}
assert pids(reuse) == [1, 2] and not ok_i(pids(reuse), [INS, other])
assert pids({1: {"ppid": 10, "ctime": 900}, 10: {"ppid": 0, "ctime": 900}}) == [1]    # the same creation time is not earlier
assert pids({1: {"ppid": 10, "ctime": 900}, 10: {"ppid": 0, "ctime": 0}}) == [1]      # no creation time: not verified
assert pids({1: {"ppid": 1, "ctime": 900}}) == [1] and pids({}) == []                  # a loop; nothing at all
# another session (its own claude 20): refused, also through a replaced shell
others = {1: {"ppid": 2, "ctime": 900}, 2: {"ppid": 3, "ctime": 880, "alive": False}, 3: {"ppid": 20, "ctime": 870},
          20: {"ppid": 7, "ctime": 300}, 7: {"ppid": 0, "ctime": 10}}
assert 20 in pids(others) and 10 not in pids(others) and not ok_i(pids(others), [INS, other])
assert len(QW.walk_chain(1, lambda p: {"ppid": p + 1, "ctime": 10 ** 6 - p})) == 32   # at most 32 steps
assert QW.walk_chain(1, lambda p: {"ppid": p + 1, "ctime": 10 ** 6 - p}, limit=3)[-1][0] == 3
if os.name != "nt": assert QW.chain_pids() == [] and QW._chain_info() == []
# live_terminals: hc ls --json, then hc get per live terminal
_calls = []
def _fh(*a, **kw):
    _calls.append(a)
    if a[0] == "ls": return 0, json.dumps({"terminals": [{"name": "inspector", "address": "w1", "state": "live"}, {"name": "x", "address": "w2", "state": "finished"}]})
    if a[0] == "get": return 0, json.dumps(INS)
    return 1, ""
QW._hc = _fh; lt = QW.live_terminals()
assert [t["name"] for t in lt] == ["inspector"] and ("get", "w1", "--json") in [c[:3] for c in _calls] and ok_i([10], lt)
QW._hc = lambda *a, **kw: (1, ""); assert QW.live_terminals() is None

class GH3:
    """fake gh: issue comments by the App bot"""
    def __init__(self): self.c, self.calls = {}, []
    def __call__(self, *a, **kw):
        self.calls.append(a)
        if a[:2] == ("issue", "comment"):
            self.c.setdefault(int(a[2]), []).append({"body": a[a.index("--body") + 1], "author": {"login": "oren-study-bot"}, "reactionGroups": []}); return 0, "u\n"
        if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": self.c.get(int(a[2]), [])})
        if a[:2] == ("api", "graphql"):          # #824: owner_q.comments reads GraphQL (-F n=<issue>)
            n = int(a[a.index("-F") + 1].split("=", 1)[1])
            return 0, json.dumps({"data": {"repository": {"issue": {"comments": {"nodes": self.c.get(n, []), "pageInfo": {"hasNextPage": False}}}}}})
        return 0, ""
g3 = GH3(); QW._gh = g3; OQ.GH = g3
h7 = FakeHerdr(); h7.status = {"inbox": "working", "orchestrator": "working"}; QW._hc, QW._run = h7.hc, h7.run
QW.is_inspector_real = QW.is_inspector
chain = [[10]]
QW._chain = lambda: chain[0]; QW.live_terminals = lambda: [INS, other]; QW._inspector_dir = lambda: Path(D)
chat_log = []; QW.log = chat_log.append
BODY = lambda i: [c["body"] for c in g3.c.get(i, [])]
N = [0]
def scenario(text="כן או לא? 1) כן 2) לא"):
    """a fresh open question (61, gates 62) with its page; -> key, t0"""
    N[0] += 1; key = f"c0ffee00000{N[0]}"; t0 = 300000 + N[0] * 10000
    QW.STATE, QW.CHAT_STATE = tmp / f"qw-chat{N[0]}.json", tmp / f"chat{N[0]}.json"; OQ.CHAT_STATE = QW.CHAT_STATE
    g3.c.clear(); g3.calls.clear(); pushes.clear(); marked.clear(); h7.sent.clear(); chat_log.clear()
    opened[:] = [{"key": key, "window": "#61", "source": "issue-61", "text": text, "gates": [62], "url": "u"}]
    QW.tick(h7.ts(), now=t0); g3.calls.clear(); return key, t0
conf = lambda: [p for p in sent() if "נרשמה תשובה מהצ'אט" in p["text"]]
# a refused chat-answer (another session): no gh call, non-zero, one log line, one owner push
key, t0 = scenario(); chain[0] = [5, 20, 1]
rc, msg = QW.chat_answer(key, "כן", "הוא אמר כן")
assert rc != 0 and not g3.calls, g3.calls
assert len([l for l in chat_log if "REFUSED" in l]) == 1 and len([p for p in sent() if "נדחתה" in p["text"]]) == 1, (chat_log, sent())
chain[0] = [10]
# #907 whoami: the chain, the inspector terminal, the verdict; it posts, sends and logs nothing (both verdicts)
g3.calls.clear(); pushes.clear(); chat_log.clear(); real_ci = QW._chain_info
for ch, want in (([(5, {"ppid": 10, "name": "python.exe"}), (10, {"ppid": 1, "name": "claude.exe"})], 0),
                 ([(5, {"ppid": 20, "name": "python.exe"}), (20, {"ppid": 1, "name": "claude.exe", "alive": False})], 1)):
    QW._chain_info = lambda ch=ch: ch
    rc, out = QW.whoami()
    assert rc == want and "claude.exe" in out and "pid 10" in out and ("verdict: INSPECTOR" in out) == (want == 0), out
    assert QW.main(["whoami"]) == want
assert "(exited)" in out and not g3.calls and not sent() and not chat_log, (g3.calls, sent(), chat_log)
QW._chain_info = real_ci
# a missing / empty / too long --quote is refused (no gh call)
for q in (None, "", "  ", "x" * 501): assert QW.chat_answer(key, "כן", q)[0] != 0 and not g3.calls
assert QW.main(["chat-answer", key, "כן"]) != 0 and QW.main(["answer", key, "כן"]) == 2     # no --quote; the old `answer` CLI refuses
assert not marked and not g3.calls
# accepted: exactly one bot record + final marker per issue (asking issue + the gated one), redacted quote
QW.R.SECRETS.append("SeCrEtToKeN"); killed0 = len(sp.killed)
assert QW.chat_answer(key, "כן", "הוא אמר כן SeCrEtToKeN")[0] == 0
for i in (61, 62):
    assert len(BODY(i)) == 2 and "via=inspector-chat" in BODY(i)[0] and "הוא אמר כן ***" in BODY(i)[0] and "SeCrEtToKeN" not in BODY(i)[0], BODY(i)   # record + final marker (#1360)
    assert OQ.record_answer(BODY(i)[0]) is None                                              # never an old-style answer record
# #1360: in force at once: final marker on both issues, ANSWERED, relay, page stopped, ✓ - no waiting period, no undo, no confirmation message
assert all(any(f"owner-answer-final:{key}" in b for b in BODY(i)) for i in (61, 62)), BODY(62)
assert marked == [(key, "כן")] and [s for s in h7.sent if "OWNER ANSWERED" in s[1]] and len(sp.killed) > killed0, (marked, h7.sent)
assert not sent() and not conf(), sent()                  # #896: no confirmation message of any kind
assert not any("OWNER ANSWER (question window" in b for i in (61, 62) for b in BODY(i))      # no second record: the chat record + final marker are it
n_final = sum(f"owner-answer-final:{key}" in b for b in BODY(61)); QW.tick(h7.ts(), now=t0 + 60); QW.tick(h7.ts(), now=t0 + 900)
assert sum(f"owner-answer-final:{key}" in b for b in BODY(61)) == n_final == 1 and marked == [(key, "כן")], "the tick adds nothing"
# a late `בטל` is just a plain message: no undo record, the answer stays
QW.tick(h7.ts(), now=t0 + 1000)
assert not any("undo" in b for i in (61, 62) for b in BODY(i)) and marked == [(key, "כן")]
# a recorded chat answer whose final marker could not be written is finished by the tick (retry)
key, t0 = scenario(); _real_fin = QW.finalize; QW.finalize = lambda *a, **k: None
QW.chat_answer(key, "כן", "כן"); QW.finalize = _real_fin
assert not marked and not any("final" in b for b in BODY(61)); QW.tick(h7.ts(), now=t0 + 5)
assert marked == [(key, "כן")] and any(f"owner-answer-final:{key}" in b for b in BODY(61))
# a page answer wins when it came first: the question is answered, a chat answer for it is refused (no open question)
key, t0 = scenario(); (QW.DIR / f"{key}.answers.json").write_text(json.dumps({"answers": {"a": "לא"}}, ensure_ascii=False), encoding="utf-8")
QW.tick(h7.ts(), now=t0 + 120); assert marked == [(key, "לא")], marked
opened.clear(); assert QW.chat_answer(key, "כן", "כן")[0] != 0 and marked == [(key, "לא")] and not any("final" in b for b in BODY(61))
# #2229: GitHub slow (rate limit / budget guard): chat-answer never waits past 30 s; every write is queued (post_or_queue), the answer is in force
import ghcache as GC
class Slow:
    """a fake GitHub that, like ghcache.call, waits 60 s per call but never past the active quick() deadline; every call fails (rc 1)"""
    def __init__(self): self.now = 0.0
    def wait(self):
        left = GC.quick_left(); self.now += 60 if left is None else min(60, left); return False
_real_clock, _real_pa, _real_ol, _real_mk = GC._clock, OQ.post_app, OQ.open_list, OQ.mark_answered
for read_ok in (True, False):                       # the open-list read works / is refused by the guard too
    key, t0 = scenario(); sl = Slow(); GC._clock = lambda: sl.now
    OQ.post_app = lambda n, text, gh=None: sl.wait()
    OQ.mark_answered = lambda *a, **k: (sl.wait(), False)[1]
    OQ.open_list = (lambda gh=None: (sl.wait(), [dict(q) for q in opened])[1]) if read_ok else (lambda gh=None: (sl.wait(), None)[1])
    st = QW.load(); st[key] = {"name": "question-61", "issue": 61, "gates": [62], "text": "כן או לא?"}; QW.save(st)
    try: rc, msg = QW.chat_answer(key, "כן", "הוא אמר כן")
    finally: GC._clock, OQ.post_app, OQ.open_list, OQ.mark_answered = _real_clock, _real_pa, _real_ol, _real_mk
    assert sl.now <= 30, f"chat_answer waited {sl.now} s on a slow GitHub (read_ok={read_ok})"
    assert rc == 0 and "queued" in msg, (rc, msg, read_ok)
    q = OQ._state().get("pending_answers", [])
    assert any(f"owner-answer:{key}" in p["text"] for p in q), (read_ok, q)
    assert {p["n"] for p in q if f"owner-answer:{key}" in p["text"]} == {61, 62}, (read_ok, q)     # the record waits in the queue for flush_pending
OQ.open_list = lambda gh=None: [dict(q) for q in opened]
print("ok qwin #803 inspector chat channel")

# ---------- #894: a page never dies while its question is open ----------
def fresh(n=1):
    global opened
    QW.STATE.write_text("{}"); opened = [{"key": f"p{i}", "window": f"#{900+i}", "source": f"issue-{900+i}", "text": f"שאלה {i}? 1) כן 2) לא"} for i in range(n)]
    sp.cmds.clear(); sp.killed.clear(); sp.live.clear(); h.sent.clear(); h.status = {"inbox": "working", "orchestrator": "working"}
    for f in QW.DIR.glob("p*"): f.unlink()
    QW._PAGED.unlink(missing_ok=True)
QW._hc, QW._run = h.hc, h.run
OQ.open_list = lambda gh=None: [dict(q) for q in opened]
OQ.mark_answered = lambda key, ans="", gh=None: True
QW._app_post = lambda n, t: True
T = lambda now: QW.tick(h.ts(), now=now)
# 1+5: dead page restarted with backoff 1, 2, 5, 10, 10 min; one restart per tick; logged once per restart
logs = []; QW.log = logs.append
fresh(); T(0); assert asked() == ["p0"]
sp.live.clear(); T(30); assert len(sp.cmds) == 1                        # backoff: not before 1 min
T(61); assert len(sp.cmds) == 2 and len([l for l in logs if "page restarted" in l]) == 1
T(62); assert len(sp.cmds) == 2                                         # alive again: nothing
for gap, n in [(120, 3), (300, 4), (600, 5), (600, 6)]:
    sp.live.clear(); t = QW.load()["p0"]["last_start"]; T(t + gap - 1); assert len(sp.cmds) == n - 1; T(t + gap); assert len(sp.cmds) == n, (gap, n)
assert len([l for l in logs if "page restarted" in l]) == 5
# 5: the 24 h timeout (page long alive, then gone) restarts at once, backoff starts over
t = QW.load()["p0"]["last_start"]; T(t + 90000)                          # alive until now
sp.live.clear(); T(t + 90001); assert len(sp.cmds) == 7, len(sp.cmds)
# 2: answered on the page but still open after 10 min -> page again, not treated as answered
fresh(); T(0); (QW.DIR / "p0.answers.json").write_text(json.dumps({"answers": {"a": "כן"}})); sp.live.clear()
T(100); assert QW.load()["p0"]["answered"] and len(sp.cmds) == 1         # relayed; still open, waiting for the confirmation
T(100 + 599); assert QW.load()["p0"]["answered"] and len(sp.cmds) == 1
T(100 + 600); e = QW.load()["p0"]; assert not e["answered"] and len(sp.cmds) == 2 and not (QW.DIR / "p0.answers.json").exists(), e
# 4: answered and confirmed closed -> entry dropped, page stopped
(QW.DIR / "p0.answers.json").write_text(json.dumps({"answers": {"a": "לא"}})); T(800); pid = QW.load()["p0"]["pid"]; opened.clear(); T(900)
assert "p0" not in QW.load() and pid not in sp.live, (QW.load(), sp.live)
# no duplicate pages for one key: many ticks with a live page start nothing
fresh(); [T(i * 60) for i in range(5)]; assert len(sp.cmds) == 1
# 3: `page <key>`: live page -> its URL, no new process; dead -> started; unknown -> rc 1; the ping carries the way
(QW.DIR / "p0.log").write_text("http://127.0.0.1:7/\n"); assert QW.page_cmd("p0", now=500) == (0, "http://127.0.0.1:7/") and len(sp.cmds) == 1
sp.live.clear(); QW.page_cmd("p0", now=501); assert len(sp.cmds) == 2
assert QW.page_cmd("nope")[0] == 1
assert "qwin.py page p0" in QW.push_text(opened[0])
fresh(); sp.live.clear(); assert QW.page_cmd("p0", now=5)[0] == 0 and asked() == ["p0"]       # no entry yet: created
# the last question-back rule: Hebrew and English, no option -> no record, gate stays closed, question and page stay open
posted = []; QW._app_post = lambda n, t: posted.append((n, t)) or True
marked = []; OQ.mark_answered = lambda key, ans="", gh=None: marked.append(key) or True
for qb in ["למה צריך את זה?", "Why do we need this?", "מה זה אומר?"]:
    fresh(); T(0); (QW.DIR / "p0.answers.json").write_text(json.dumps({"answers": {"a": qb}}), encoding="utf-8"); sp.live.clear(); h.sent.clear()
    T(10)
    e = QW.load()["p0"]
    assert not e.get("answered") and not posted and not marked, (qb, posted, marked)
    assert any("FOLLOW-UP QUESTION" in m and qb in m for _, m in h.sent), h.sent
    assert len(sp.cmds) == 2 and not (QW.DIR / "p0.answers.json").exists(), qb                    # page back at once
    assert OQ.open_list() and QW.chat_answer.__name__                                              # still open
assert QW.question_back("2?", "מה? 1) כן 2) לא") is False and QW.question_back("Yes?", "ok? 1) Yes 2) No") is False
assert QW.question_back("כן", "x? 1) כן 2) לא") is False and QW.question_back("למה?", "x? 1) כן 2) לא") is True
fresh(); T(0); (QW.DIR / "p0.answers.json").write_text(json.dumps({"answers": {"a": "כן"}})); T(5)      # a real answer still counts
assert QW.load()["p0"]["answered"] and marked == ["p0"] and posted, (marked, posted)
print("ok qwin #894 page always alive")
# #2679: a CLI answer saved DURING the tick (after it loaded its state) gives no second OWNER ANSWERED note from the page branch
fresh(); T(0); (QW.DIR / "p0.answers.json").write_text(json.dumps({"answers": {"a": "כן"}})); h.sent.clear(); marked.clear(); posted.clear()
_pa = QW.page_answer
def _race(key):
    st = QW.load(); st[key]["answered"] = True; QW.save(st)          # the CLI answer lands now, after the tick's own load()
    return _pa(key)
QW.page_answer = _race
try: T(5)
finally: QW.page_answer = _pa
assert not [m for _, m in h.sent if "OWNER ANSWERED" in m] and not marked and not posted, (h.sent, marked, posted)
print("ok qwin #2679 no duplicate answered note")

# #368 real process: the real _spawn starts the real ask.py (no browser), the URL is read from its log,
# an answer POSTed to the page lands in <key>.answers.json and page_answer reads it
import importlib, time, urllib.request
os.environ["ASK_NO_BROWSER"] = "1"
real = importlib.reload(QW); real.DIR, real.log = tmp / "real", lambda m: None
pid = real.start_page({"key": "r1", "text": "איזה צבע? 1) ירוק 2) כחול"})
try:
    assert pid > 0
    for _ in range(100):
        if real.page_url("r1"): break
        time.sleep(0.1)
    url = real.page_url("r1"); assert url.startswith("http://127.0.0.1:"), (tmp / "real" / "r1.log").read_text()
    html = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
    assert "איזה צבע?" in html and "ירוק" in html and 'dir="rtl"' in html
    urllib.request.urlopen(urllib.request.Request(url + "answer", data=json.dumps({"a": "כחול"}).encode(), method="POST"), timeout=5)
    for _ in range(100):
        if real.page_answer("r1") is not None: break
        time.sleep(0.1)
    assert real.page_answer("r1") == "כחול", real.page_answer("r1")
finally:
    real._kill(pid)
print("ok qwin real ask.py page")

# ---------- #872: console mirror (fake HTTP) ----------
import console_mirror as CM
REAL_ANSWER = QW.answer                                           # #971: the mirror section replaces QW.answer by a fake
os.environ["PRIVATE_NAMES"] = "Zorvak"; os.environ["PRIVATE_NAMES_FILE"] = str(tmp / "none.txt")   # #971: the push is scrubbed and refused without a names list
CM.STATE = tmp / "console_mirror.json"; CM.log = lambda m: None
CM.CONF = tmp / "console.json"; CM.CONF.write_text(json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk"}))
Q1 = {"key": "aaaaaaaaaaaa", "window": "#5", "source": "issue-5", "text": "לאשר? 1) כן (מומלץ) 2) לא", "gates": [5], "at": "2026-11-28T10:00:00Z"}
NOTE = {"key": "bbbbbbbbbbbb", "window": "ai-observer", "source": "ai-observer", "text": "PR #7 waits for your merge", "gates": [], "at": ""}
class FakeNet:
    def __init__(self): self.calls, self.fail, self.rows = [], False, []
    def __call__(self, method, url, key, body=None):
        if url.endswith("/api/console/questions?state=open"): return 200, {"questions": []}   # #1619: the every-tick open-rows read of close_gone is not a push
        self.calls.append((method, url.split("test")[1], key, body))
        if self.fail: return 0, {}
        return 200, ({"questions": self.rows} if method == "GET" else {"ok": True})
net = FakeNet(); CM.http = net
answers = []
CM.QW.answer = lambda k, t, **kw: answers.append((k, t, kw)) or {}
OQ.open_list = lambda gh=None: [dict(Q1), dict(NOTE)]
CM.tick(now=1000, answers=False)
posts = [c for c in net.calls if c[0] == "POST"]
q = next(c for c in posts if c[1] == "/api/console/question")
assert q[2] == "pk" and q[3]["key"] == Q1["key"] and q[3]["repo"] == R.REPO and q[3]["issue"] == 5 and q[3]["gates"] == [5]
assert q[3]["options"] == ["כן (מומלץ)", "לא"] and q[3]["recommended"] == "כן" and q[3]["text_he"] and q[3]["asked_at"] > 0, q
assert [c for c in posts if c[1] == "/api/console/notice"][0][3]["text_he"].startswith("PR #7"), posts
# shadow: no pull; unchanged within 10 min: no push; notice never twice
net.calls.clear(); net.rows = [{"repo": R.REPO, "key": Q1["key"], "answer": "כן", "via": "console"}]
CM.tick(now=1100, answers=False)
assert net.calls == [] and answers == [], (net.calls, answers)
CM.tick(now=1000 + CM.EVERY_S + 1, answers=False)
assert [c[1] for c in net.calls] == ["/api/console/question"], net.calls     # the refresh; the notice is not sent again
# true: the D1 answer -> one qwin.answer with via; a second tick -> none
net.calls.clear(); CM.tick(now=1200, answers=True); CM.tick(now=1300, answers=True)
assert answers == [(Q1["key"], "כן", {"via": "console"})], answers
# #885: an answer tapped on the chat card (via=chat-card) is pulled with that via
answers.clear(); st = CM._load(); st["pulled"] = []; CM._save(st); net.rows = [{"repo": R.REPO, "key": Q1["key"], "answer": "לא", "via": "chat-card"}]
CM.tick(now=1250, answers=True); assert answers == [(Q1["key"], "לא", {"via": "chat-card"})], answers
# already answered another way (question no longer open) -> no record
answers.clear(); st = CM._load(); st["pulled"] = []; CM._save(st)
OQ.open_list = lambda gh=None: [dict(NOTE)]
CM.tick(now=1400, answers=True); assert answers == [], answers
# an API failure: tick returns True, never raises, retried next tick (digest not stored)
OQ.open_list = lambda gh=None: [dict(Q1, key="cccccccccccc")]; net.fail = True
assert CM.tick(now=2000, answers=True) is True
net.fail = False; net.calls.clear(); assert CM.tick(now=2001, answers=False) is False
assert any(c[3] and c[3].get("key") == "cccccccccccc" for c in net.calls)
print("ok qwin console mirror")

# ---------- #971: console sync (chat-card answer closes everywhere, one alarm) and the chat answer at once ----------
QW.answer = REAL_ANSWER; QW.log = lambda m: None
marked = []; OQ.mark_answered = lambda key, answer="", gh=None: (marked.append((key, answer)), True)[1]   # the #894 section re-defined it
scenario.__globals__['marked'] = marked
QW._spawn, QW._kill, QW._alive = sp.spawn, sp.kill, sp.alive; sp.live.clear()
_scenario = scenario
def scenario(text="כן או לא? 1) כן 2) לא"):             # the #803 one numbers its keys 'c0ffee00000<N>': 13 characters from N = 10
    N[0] += 1; key = f"c0ffee{N[0]:06d}"; t0 = 300000 + N[0] * 10000
    QW.STATE, QW.CHAT_STATE = tmp / f"qw-chat{N[0]}.json", tmp / f"chat{N[0]}.json"; OQ.CHAT_STATE = QW.CHAT_STATE
    g3.c.clear(); g3.calls.clear(); pushes.clear(); marked.clear(); h7.sent.clear(); chat_log.clear()
    opened[:] = [{"key": key, "window": "#61", "source": "issue-61", "text": text, "gates": [62], "url": "u"}]
    QW.tick(h7.ts(), now=t0); g3.calls.clear(); return key, t0
QW.is_inspector = QW.is_inspector_real; chain[0] = [10]; QW._chain = lambda: chain[0]; QW.live_terminals = lambda: [INS, other]; QW._inspector_dir = lambda: Path(D)
OQ.open_list = lambda gh=None: [dict(q) for q in opened]
QW._gh = g3; OQ.GH = g3; QW._hc, QW._run = h7.hc, h7.run

# a) an answer tapped on the chat card: the page stops, one App record per issue (via chat-card), the gate opens; no message of any kind (#896)
key, t0 = scenario(); killed0 = len(sp.killed); pushes.clear()
done = QW.answer(key, "כן", via="chat-card")
assert not sent(), sent()
assert "telegram" not in done and done.get("stopped") and len(sp.killed) > killed0 and marked == [(key, "כן")], (done, marked)
for i in (61, 62): assert len(BODY(i)) == 1 and "via chat-card" in BODY(i)[0] and f"<!-- owner-answer:{key} -->" in BODY(i)[0], BODY(i)
qc = {"body": OQ.body(key, "#61", "כן או לא?", gates=(62,), he="כן או לא?"), "author": {"login": "igalgerman"}, "reactionGroups": []}
assert OQ.gate(62, g3.c[62], [qc]) == ["כן"] and OQ.gate(61, g3.c[61], [qc]) == ["כן"], "owner_q gate opens (exit 0) on the asking and the gated issue"
# the same question answered on the PC page: still no message anywhere (#896)
key, t0 = scenario(); pushes.clear(); QW.answer(key, "לא")
assert not sent(), sent()

# b) #1360: a chat answer is in force at once whatever console_answers says (no card, no console.json, no waiting period)
R.CFG["console_answers"] = True
_conf_json = CM.CONF.read_text(); CM.CONF.unlink()
key, t0 = scenario(); QW.chat_answer(key, "כן", "הוא אמר כן")
assert marked == [(key, "כן")] and all(any(f"owner-answer-final:{key}" in b for b in BODY(i)) for i in (61, 62)), (marked, BODY(61))
assert not [s for s in h7.sent if "console.json" in s[1] or "not shown on the card" in s[1]], h7.sent
CM.CONF.write_text(_conf_json)

# c) the mirror no longer carries chat answers to the card (nothing pending, nothing pulled back); the question text is still scrubbed
class FakeNet2:
    def __init__(self): self.calls, self.fail, self.prows, self.rows = [], False, [], []
    def __call__(self, method, url, key, body=None):
        self.calls.append((method, url.split("test")[1], key, body))
        if self.fail: return 0, {}
        if method == "GET": return 200, ({"pending": self.prows} if "/pending" in url else {"questions": self.rows})
        return 200, {"ok": True}
    posts = lambda self, path: [c for c in self.calls if c[0] == "POST" and c[1] == path]
net2 = FakeNet2(); CM.http = net2; CM.STATE = tmp / "cm971.json"; CM.CONF.write_text(json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk"}))
key, t0 = scenario(); QW.chat_answer(key, "כן", "Zorvak אמר כן")
opened[0]["text"] = "Zorvak רוצה? 1) כן 2) לא"; net2.calls.clear(); assert CM.tick(now=t0 + 110, answers=True) is False
assert not net2.posts("/api/console/pending") and not [c for c in net2.calls if "/pending" in c[1]], net2.calls
assert "Zorvak" not in json.dumps(net2.posts("/api/console/question")[0][3], ensure_ascii=False)         # the question text is scrubbed
# the push is refused without a names list (#876): nothing is sent, the tick fails
net2.prows = []; del os.environ["PRIVATE_NAMES"]; net2.calls.clear(); CM.STATE = tmp / "cm971e.json"
assert CM.tick(now=t0 + 200, answers=True) is True and not [c for c in net2.calls if c[0] == "POST"], net2.calls
os.environ["PRIVATE_NAMES"] = "Zorvak"

# d) one alarm after 30 minutes without a good sync (HTTP timeout 10 s, a failure retries next tick, the alarm re-arms after a good sync)
assert CM.HTTP_S == 10
CM.STATE = tmp / "cm971f.json"; OQ.open_list = lambda gh=None: [dict(Q1)]; h7.sent.clear(); net2.fail = False; net2.prows = []
assert CM.tick(now=10000, answers=True) is False
net2.fail = True
for t in (10100, 10600, 11500, 11799): assert CM.tick(now=t, answers=True) is True
assert not [s for s in h7.sent if "console" in s[1].lower() and s[0] == "orchestrator"], h7.sent
CM.tick(now=11800, answers=True); CM.tick(now=11900, answers=True); CM.tick(now=15000, answers=True)
al = [s for s in h7.sent if s[0] == "orchestrator" and "console" in s[1].lower()]; assert len(al) == 1, h7.sent
net2.fail = False; assert CM.tick(now=16000, answers=True) is False
net2.fail = True; CM.tick(now=16100, answers=True); CM.tick(now=16000 + 1800, answers=True)
assert len([s for s in h7.sent if s[0] == "orchestrator" and "console" in s[1].lower()]) == 2, h7.sent
R.CFG["console_answers"] = False
print("ok qwin #971 console sync + chat answer at once")

# ---------- #1299: a chat OK on a merge-OK question comes into force and opens the gate for that PR head ----------
# Real path: merge-ok question open (card only, no watchdog entry) -> qwin.chat_answer (inspector) -> final marker at once (#1360)
# -> owner_q.gate -> merge_ok.gate_state. Records are never hand-built.
import merge_ok as MOK
HEAD1, HEAD2 = "a" * 40, "b" * 40
QW.answer = REAL_ANSWER; QW.log = lambda m: None
chain[0] = [10]; QW._chain = lambda: chain[0]; QW.is_inspector = QW.is_inspector_real
QW.live_terminals = lambda: [INS, other]; QW._inspector_dir = lambda: Path(D)
OQ.open_list = lambda gh=None: [dict(q) for q in opened]
OQ.mark_answered = lambda key, answer="", gh=None: (marked.append((key, answer)), True)[1]
CM.CONF = tmp / "console.json"                               # #1363: explicit, whatever ran before
CM.CONF.write_text(json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk"}))
def mo_question(head, pr=7, n=None):
    text = MOK.question(pr, head, f"Tier R rule {N[0] if n is None else n}", "VERDICT: PASS", R.REPO)   # unique key per scenario (comments are cached per key)
    return OQ.key_of("#61", text), text
def mo_scenario(head=HEAD1):
    """the merge-ok question for `head` is open on the card (issues 61 + 62); -> key, t0"""
    N[0] += 1; t0 = 300000 + N[0] * 10000
    key, text = mo_question(head)
    QW.STATE, QW.CHAT_STATE = tmp / f"qw-mo{N[0]}.json", tmp / f"mo{N[0]}.json"; OQ.CHAT_STATE = QW.CHAT_STATE
    g3.c.clear(); g3.calls.clear(); pushes.clear(); marked.clear(); h7.sent.clear()
    opened[:] = [{"key": key, "window": "#61", "source": "#61", "text": text, "gates": [61, 62], "url": "u"}]
    QW.tick(h7.ts(), now=t0); g3.calls.clear(); return key, t0
def mo_gate(head, key_head=HEAD1, comments=None):
    """merge_ok.gate_state for `head` with the real owner_q.gate, reading the fake issues; the questions of both heads exist"""
    qcs = [{"body": OQ.body(mo_question(h)[0], "#61", mo_question(h)[1], gates=(61, 62)), "author": {"login": "igalgerman"}, "reactionGroups": []} for h in (HEAD1, HEAD2)]   # the current scenario's questions
    ics = comments or g3.c
    return MOK.gate_state(7, head, [61, 62], read=lambda n: (ics.get(n, []), qcs))
for cr in (False, True):                                  # #1360: in force at once, whatever console_answers says
    R.CFG["console_answers"] = cr
    # 1) a chat OK opens the gate for exactly that head at once (no card, no waiting), not for another
    key, t0 = mo_scenario()
    assert mo_gate(HEAD1) == "closed", "before the answer: closed"
    assert QW.chat_answer(key, MOK.OK, "כן, תמזג")[0] == 0
    assert marked == [(key, MOK.OK)] and all(any(f"owner-answer-final:{key}" in b for b in BODY(i)) for i in (61, 62)), (marked, BODY(61))
    assert mo_gate(HEAD1) == "open", "a chat OK in force at once opens the gate for every issue of the PR head"
    assert mo_gate(HEAD2) == "closed", "an older/newer head is a different question: closed"
    assert OQ.main(["gate", "61"]) in (0, 1)              # CLI path still runs
# 2) the 'not now' option is recorded but never opens the gate
key, t0 = mo_scenario(); assert QW.chat_answer(key, MOK.LATER, "לא עכשיו")[0] == 0
assert marked == [(key, MOK.LATER)] and mo_gate(HEAD1) == "closed"
# 3) a record not written by the App bot never opens it (the same comments, authored by the owner login)
key, t0 = mo_scenario(); QW.chat_answer(key, MOK.OK, "כן")
forged = {n: [{**c, "author": {"login": "igalgerman"}} for c in g3.c[n]] for n in (61, 62)}
OQ.CHAT_STATE.write_text("{}", encoding="utf-8")   # #2780: the local chat record is the real answer (#2634), not a forgery: leave it out here
assert mo_gate(HEAD1, comments=forged) == "closed", "records not written by the App bot"
# a plain comment (any author) that says OK, or an agent's own text, is never an answer
plain = {n: [{"body": MOK.OK, "author": {"login": a}, "reactionGroups": []} for a in ("igalgerman", "oren-study-bot")] for n in (61, 62)}
assert mo_gate(HEAD1, comments=plain) == "closed", "free comment text never counts"
# 4) chat-answer for a merge-ok question accepts only the two option strings; anything else is refused naming both, nothing is written
key, t0 = mo_scenario()
for bad in ("כן", "מאשר", "approved", MOK.OK + " ", "1", "מאשר מיזוג, אבל רק אחרי X"):
    g3.calls.clear(); rc, msg = QW.chat_answer(key, bad, "הוא אמר כן")
    if bad == MOK.OK + " ": assert rc == 0, "surrounding whitespace is trimmed to the exact option"; g3.c.clear(); continue
    assert rc != 0 and MOK.OK in msg and MOK.LATER in msg and not g3.calls and not g3.c, (bad, rc, msg)
key, t0 = mo_scenario(); assert QW.chat_answer(key, MOK.LATER, "q")[0] == 0 and any("owner-answer:" in b and f"{MOK.LATER}" in b for b in BODY(61))
# a normal (non merge-ok) question still takes free text
key, t0 = scenario(); assert QW.chat_answer(key, "בכל זאת כך", "q")[0] == 0
# 5) a chat answer for a question that is not open (another head's, or one answered elsewhere) is refused: exact question only
key, t0 = mo_scenario(); opened.clear(); g3.calls.clear()
assert QW.chat_answer(key, MOK.OK, "כן")[0] != 0 and not g3.calls and mo_gate(HEAD1) == "closed"
# 6) #1360 review: an answer the owner undid before #1360 stays undone; a new chat answer after it relays its own words
bot = lambda b: {"body": b, "author": {"login": "oren-study-bot"}, "reactionGroups": []}
for legacy in ("marker", "local"):                        # the undo on the issues (bot marker), or only in the local qwin_chat.json entry
    key, t0 = mo_scenario()
    for n in (61, 62):
        g3.c.setdefault(n, []).append(bot(OQ.chat_answer_body(key, MOK.LATER, "לא עכשיו")))
        if legacy == "marker": g3.c[n].append(bot(f"<!-- owner-answer-undo:{key} -->"))
        OQ.touch(n)                                       # our own write: the 60 s comment cache must not hide it (#912)
    if legacy == "local": QW.save_chat({key: {"answer": MOK.LATER, "quote": "לא עכשיו", "seen": t0, "name": "question-61", "issue": 61, "gates": [61, 62], "merge_ok": True, "undo": True}})
    QW.tick(h7.ts(), now=t0 + 60); QW.tick(h7.ts(), now=t0 + 900)
    assert not marked and not any("owner-answer-final" in b for i in (61, 62) for b in BODY(i)) and mo_gate(HEAD1) == "closed", (legacy, marked, BODY(61))
    assert QW.chat_answer(key, MOK.OK, "כן, תמזג")[0] == 0
    assert marked == [(key, MOK.OK)] and mo_gate(HEAD1) == "open" and QW.load_chat()[key]["answer"] == MOK.OK, (legacy, marked)
R.CFG["console_answers"] = False
print("ok qwin #1299 merge-ok chat answer")

# ---------- #1301: console unavailable -> the merge-OK question also gets the local Hebrew question page (no push, no reminder) ----------
# Real path: merge-ok question open -> qwin.tick (page) -> the owner's tap (ask.py answers file) -> qwin.answer -> owner_q.gate -> merge_ok.gate_state.
import time as _t
iso = lambda t: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))
CONF_OK = json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk"})
CM.CONF.write_text(CONF_OK); CM.http = net2; net2.fail = False; net2.prows = []; net2.rows = []
def mo4(head=HEAD1):
    """a merge-ok question for `head` asked at t0; fresh state; -> key, t0 (epoch seconds, so the question's `at` is real)"""
    N[0] += 1; t0 = 1_800_000_000 + N[0] * 100_000
    key, text = mo_question(head)
    QW.STATE, QW.CHAT_STATE = tmp / f"qw-m4{N[0]}.json", tmp / f"m4{N[0]}.json"; OQ.CHAT_STATE = QW.CHAT_STATE; CM.STATE = tmp / f"cm4{N[0]}.json"
    QW.DIR = tmp / f"q4{N[0]}"; g3.c.clear(); g3.calls.clear(); pushes.clear(); marked.clear(); h7.sent.clear(); sp.cmds.clear(); net2.calls.clear()
    CM.CONF.write_text(CONF_OK); R.CFG["console_answers"] = True; net2.fail = False
    opened[:] = [{"key": key, "window": "#61", "source": "#61", "text": text, "gates": [61, 62], "url": "u", "at": iso(t0)}]
    return key, t0
def tap(key, a):
    """the owner taps `a` on the PC page: what ask.py writes"""
    (QW.DIR / f"{key}.answers.json").write_text(json.dumps({"answers": {"a": a}}, ensure_ascii=False), encoding="utf-8")
def no_channels(key):
    """no message, no phone push, no reminder for the question"""
    assert not sent(), sent()
    assert not [s for s in h7.sent if s[0] in QW.PUSHERS and key in s[1]], h7.sent
    assert not (QW.load().get(key) or {}).get("via"), QW.load()
# 1) each of the three "unavailable" cases -> exactly one page with exactly the two options (more ticks add none)
def case_noconf(key, t0): CM.CONF.unlink(); return t0 + 60
def case_off(key, t0): R.CFG["console_answers"] = False; return t0 + 60
def case_stuck(key, t0):
    net2.fail = True; CM.tick(now=t0 + 5, answers=True)                       # the mirror cannot reach the card
    assert key not in (CM._load().get("carded") or []); QW.tick(h7.ts(), now=t0 + 1799); assert not sp.cmds, "29 min: still waiting for the card"
    return t0 + 1800
for name, case in (("no console.json", case_noconf), ("answers off", case_off), ("30 min not on the card", case_stuck)):
    key, t0 = mo4(); now = case(key, t0)
    QW.tick(h7.ts(), now=now); QW.tick(h7.ts(), now=now + 60); QW.tick(h7.ts(), now=now + 7300)       # 2 h later too: no reminder
    assert asked() == [key], (name, asked())
    pg = json.loads((QW.DIR / f"{key}.json").read_text(encoding="utf-8"))["questions"][0]
    assert pg["options"] == [MOK.OK, MOK.LATER] and not pg.get("other") and not pg.get("free"), (name, pg)
    assert QW.load()[key]["pid"] and QW.page_data({"key": key, "text": opened[0]["text"]})["questions"][0]["options"] == [MOK.OK, MOK.LATER]
    no_channels(key)
    assert mo_gate(HEAD1) == "closed", "an open page alone opens nothing"
# 2) approve on the page: the exact approve string is recorded, the gate opens for THAT head only
key, t0 = mo4(); case_noconf(key, t0); QW.tick(h7.ts(), now=t0 + 60); tap(key, MOK.OK); QW.tick(h7.ts(), now=t0 + 120)
for i in (61, 62): assert any(f"owner-answer:{key}" in b and f": {MOK.OK}\n" in b and "via" not in b.split("\n")[0] for b in BODY(i)), BODY(i)
assert marked == [(key, MOK.OK)] and mo_gate(HEAD1) == "open" and mo_gate(HEAD2) == "closed", (marked, mo_gate(HEAD1))
assert QW.load()[key].get("answered") is True; no_channels(key)
# "not now": recorded, gate stays closed
key, t0 = mo4(); case_noconf(key, t0); QW.tick(h7.ts(), now=t0 + 60); tap(key, MOK.LATER); QW.tick(h7.ts(), now=t0 + 120)
assert marked == [(key, MOK.LATER)] and mo_gate(HEAD1) == "closed" and any(MOK.LATER in b for b in BODY(61))
# 3) console available: unchanged, card only: no page however long it waits
key, t0 = mo4(); assert CM.tick(now=t0 + 5, answers=True) is False and key in CM._load()["carded"], "the mirror put it on the card"
for dt in (60, 1800, 7300, 90000): QW.tick(h7.ts(), now=t0 + dt)
assert not sp.cmds and key not in QW.load() and not (QW.DIR / f"{key}.json").exists(), "console available: no page"
no_channels(key)
#    ... and when it comes back after the page started: the same question, no second page, no second question on the issue
key, t0 = mo4(); R.CFG["console_answers"] = False; QW.tick(h7.ts(), now=t0 + 60); assert asked() == [key]
R.CFG["console_answers"] = True; assert CM.tick(now=t0 + 100, answers=True) is False
QW.tick(h7.ts(), now=t0 + 160); QW.tick(h7.ts(), now=t0 + 5000)
assert asked() == [key] and len(opened) == 1 and not [c for c in g3.calls if "issue" in c and "comment" in c], (asked(), g3.calls)
no_channels(key)
# 4) a chat answer (inspector) is in force at once also with the page open: for exactly that head, nothing else
key, t0 = mo4(); case_noconf(key, t0); QW.tick(h7.ts(), now=t0 + 60); assert QW.chat_answer(key, MOK.OK, "כן")[0] == 0
assert marked == [(key, MOK.OK)] and mo_gate(HEAD1) == "open" and mo_gate(HEAD2) == "closed"
# a normal (non merge-ok) question keeps its page + free answer (unchanged)
key, t0 = scenario(); assert QW.load()[key]["pid"] and json.loads((QW.DIR / f"{key}.json").read_text(encoding="utf-8"))["questions"][0]["other"] is True
R.CFG["console_answers"] = False; CM.CONF.write_text(CONF_OK)
print("ok qwin #1301 merge-ok PC page when the console is unavailable")

# ---- #905: a test-prefixed question is never planned as a page, and an owner question of a test window never reaches the owner ----
_tb = OQ.body(OQ.TEST_PREFIX + "0123456789"[:8], "#9", "QUESTION: did the page open?")
assert OQ.open_questions([{"body": _tb, "url": "u"}]) == [], "a test key is not open, so qwin plans no page for it"
print("ok qwin #905 test question keys are never open")

# #1419: a session that reports the PushNotification tool missing is not chosen again; when none can push: one log line + one alarm, the page stays
QW.NOPUSH.unlink(missing_ok=True)
logged.clear(); QW.log = logged.append; h5 = FakeHerdr(); QW._hc, QW._run = h5.hc, h5.run
st = {"m1": {"name": "question-m1", "since": 0, "via": "inbox", "pushed": 0},
      "m2": {"name": "question-m2", "since": 0, "via": "orchestrator", "pushed": 0}}
h5.screen = {"inbox": "> PHONE PUSH (owner-q:m1, #390) ...\nPUSH-RESULT m1 failed no such tool: PushNotification is not available in this session\n",
             "orchestrator": "> PHONE PUSH (owner-q:m2, #390) ...\nPUSH-RESULT m2 failed Not sent because you're active in this terminal\n"}
QW.check_pushes(st, now=60)
assert QW.nopush() == {"inbox"}, QW.nopush()                                   # only the missing tool counts, not 'active in this terminal'
assert "via" not in st["m1"] and not st["m1"].get("not_sent"), st["m1"]        # m1 can be handed to another session
assert st["m2"]["not_sent"], st["m2"]
assert any("inbox" in l and "no PushNotification tool" in l for l in logged), logged
# tick: the next push goes only to a session that can push
h5.status = {"inbox": "idle", "orchestrator": "idle"}; opened.append({"key": "k9", "window": "#9", "source": "issue-9", "text": "שאלה 9?", "url": "u9"})
st0 = QW.load(); st0["m1"] = {"name": "question-m1", "since": 0, "pushed": 0, "pid": 1, "last_start": 5000}; QW.save(st0); QW._alive = lambda pid: True
QW.tick(h5.ts(), now=5000)
p9 = [s[0] for s in h5.sent if "PushNotification" in s[1]]
assert p9 and set(p9) == {"orchestrator"}, (p9, h5.sent)                      # never the inbox (no tool there)
# no session can push: one log line and one alarm (hc send), the question page stays open, nothing is sent to pushers as a push
QW.mark_nopush("orchestrator"); logged.clear(); h5.sent.clear()
opened.append({"key": "k10", "window": "#10", "source": "issue-10", "text": "שאלה 10?", "url": "u10"})
QW.tick(h5.ts(), now=5100); QW.tick(h5.ts(), now=5200)
assert not [s for s in h5.sent if "PHONE PUSH" in s[1]], h5.sent
assert sum("ALARM" in s[1] and "phone push" in s[1] for s in h5.sent) == 1, h5.sent                 # once, not every tick
assert sum("no session can send a phone push" in l for l in logged) == 1, logged
assert "k10" in QW.load() and QW.load()["k10"]["pid"], "the page still starts"
QW.NOPUSH.unlink(missing_ok=True)
print("ok qwin #1419 sessions without PushNotification are skipped, alarm when none can push")

# ---------- #1363: review notes of #1357 ----------
# 1) merge-ok pages share nothing with the window cap of regular questions
_mk = lambda k, text, src: {"key": k, "source": src, "text": text, "gates": []}
_reg = [_mk(f"r{i}", f"question {i}?", f"#9{i}") for i in range(QW.MAX_WINDOWS)]
_mo = {"key": "mo1", "source": "#70", "text": mo_question(HEAD1)[1], "gates": [70]}
_st = {q["key"]: {"name": QW.win_name(q), "text": q["text"], "since": 0} for q in _reg}
assert QW.plan(_reg + [_mo], [], _st, 10, down={"mo1"})[0] == [_mo], "cap full of regular windows: the merge-ok page still starts"
_stm = {"mo1": {"name": QW.win_name(_mo), "text": _mo["text"], "since": 0}}
_reg2 = [_mk(f"s{i}", f"question {i}?", f"#8{i}") for i in range(QW.MAX_WINDOWS)]
assert QW.plan([_mo] + _reg2, [], _stm, 10, down={"mo1"})[0] == _reg2, "an open merge-ok page takes no regular slot"
# 2) options that do not parse: the page still has exactly the two options
_bad = {"key": "mo2", "text": "אישור מיזוג: PR #7 - בלי אפשרויות\nhttps://github.com/x/y/pull/7\nmerge-ok PR #7 head " + HEAD1}
_it = QW.page_data(_bad)["questions"][0]
assert _it["options"] == [MOK.OK, MOK.LATER] and not _it.get("free") and not _it.get("other"), _it
# 4) a swallowed exception is logged
_logs = []; _lg = QW.log; QW.log = _logs.append; _ld = CM._load
CM._load = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
QW.merge_ok_console_down({"key": "k", "at": iso(0)}, 10); CM._load = _ld; QW.log = _lg
assert any("boom" in m for m in _logs), _logs
# 3) the carded flag is cleared when the console dies later; the 30 min restart from the last good push
key, t0 = mo4(); assert CM.tick(now=t0 + 5, answers=True) is False and key in CM._load()["carded"]
net2.fail = True; CM.tick(now=t0 + 5 + CM.EVERY_S, answers=True)
assert key not in (CM._load().get("carded") or []), "console died: no longer carded"
assert QW.merge_ok_console_down(opened[0], t0 + 5 + CM.EVERY_S + 1) == "", "just died: the 30 minutes start from the last good push"
assert QW.merge_ok_console_down(opened[0], t0 + 5 + 1800) != "", "dead for 30 min: the PC page"
net2.fail = False
# 5) console back: the PC page closes (no second answer path); an already tapped page is still read
key, t0 = mo4(); R.CFG["console_answers"] = False; QW.tick(h7.ts(), now=t0 + 60); assert asked() == [key] and QW.load()[key]["pid"]
R.CFG["console_answers"] = True; assert CM.tick(now=t0 + 100, answers=True) is False
QW.tick(h7.ts(), now=t0 + 160); assert key not in QW.load(), "console back: the page entry is closed"
key, t0 = mo4(); R.CFG["console_answers"] = False; QW.tick(h7.ts(), now=t0 + 60); tap(key, MOK.OK)
R.CFG["console_answers"] = True; CM.tick(now=t0 + 100, answers=True); QW.tick(h7.ts(), now=t0 + 160)
assert marked == [(key, MOK.OK)], "a tap already made is not lost when the console returns"
R.CFG["console_answers"] = False; CM.CONF.write_text(CONF_OK)
print("ok qwin #1363 merge-ok review notes")

# ---------- #2096: a page is never re-opened wrongly, an unreadable list changes nothing, duplicates show one page ----------
QW.log = logs.append; QW._spawn, QW._kill, QW._alive = sp.spawn, sp.kill, sp.alive   # earlier sections swap in the real ones
fresh(); logs.clear(); T(0); assert asked() == ["p0"]
# 1) an answered question (chat answer) never gets its page again, even when the answer is not yet seen as closed on GitHub
cs = QW.load_chat(); cs["p0"] = {"answer": "כן", "quote": "כן", "seen": 0, "final": True}; QW.save_chat(cs)
e = QW.load(); e["p0"]["answered"] = True; e["p0"]["answered_at"] = 0; QW.save(e); sp.live.clear()
T(5000); T(90000); assert len(sp.cmds) == 1 and QW.load()["p0"]["answered"], "chat answered: no page again"
# 2) an unreadable open list opens no page, restarts nothing and logs the cause
fresh(2); T(0); sp.live.clear(); n0 = len(sp.cmds); logs.clear()
_ol = OQ.open_list; OQ.open_list = lambda gh=None: None
T(500); assert len(sp.cmds) == n0 and any("open list" in l for l in logs), (len(sp.cmds), logs)
OQ.open_list = _ol
# 3) two open questions, same gate, same text: one page; answering one closes the other
fresh(1); a = dict(opened[0], key="d1", gates=[2087], at="1"); b = dict(a, key="d2", at="2", source="review-2087"); opened[:] = [a, b]
T(0); assert asked() == ["d1"], asked()
marks = []
def _ma(key, ans="", gh=None): marks.append(key); return True
OQ.mark_answered = _ma
_real_ol = OQ.open_list
OQ.open_list = lambda gh=None: [dict(q) for q in opened if q["key"] not in marks]      # like the real one: an answered key drops out of the list
QW.answer("d1", "כן"); assert sorted(marks) == ["d1", "d2"], marks
marks.clear(); QW.answer("d2", "כן"); assert sorted(marks) == ["d1", "d2"], "either of the twins answers both"
OQ.open_list = _real_ol
OQ.mark_answered = lambda key, ans="", gh=None: True
# 4) a key that already had its page (entry gone, question still open) gets no second page; a gone question is forgotten
fresh(1); T(0); assert asked() == ["p0"]
QW.STATE.write_text("{}"); T(60); assert asked().count("p0") == 1, asked()
keep = list(opened); opened.clear(); T(120); assert "p0" not in QW.paged(); opened[:] = keep
# 5) the owner closed a live page (ask.py left <key>.closed, process gone): never restarted; by hand it comes back
QW.save_chat({}); fresh(1); QW.log = logs.append; logs.clear(); T(0); assert asked() == ["p0"]
sp.live.clear(); (QW.DIR / "p0.closed").write_text("")
for t in (100, 400, 1000, 90000): T(t)
assert len(sp.cmds) == 1 and QW.load()["p0"]["closed"] and len([l for l in logs if "owner closed" in l]) == 1, (len(sp.cmds), logs)
assert QW.page_cmd("p0", now=91000)[0] == 0 and len(sp.cmds) == 2 and not (QW.DIR / "p0.closed").exists(), "by hand: the page again"
print("ok qwin #2096 pages once per key")

# ---------- #2562: ask_page switch + daily count of page answers ----------
QW.save_chat({}); QW._PAGE_ANS.unlink(missing_ok=True)
# (1) ask_page = false: no page, no window, no phone push; the answer path still works
R.CFG["ask_page"] = False
fresh(1); T(0)
assert asked() == [] and not [s for s in h.sent if "owner-q:p0" in s[1]], (asked(), h.sent)
assert QW.answer("p0", "כן").get("answered"), "qwin.answer still works with ask_page=false"
# (2) ask_page = true (and unset = default true): the page starts as before
R.CFG["ask_page"] = True
fresh(1); T(0); assert asked() == ["p0"], asked()
del R.CFG["ask_page"]; assert QW.ask_page() is True, "default is true"
fresh(1); T(0); assert asked() == ["p0"], asked()
# (3) a page answer is counted (last 24 h only) and the daily report prints it
QW._PAGE_ANS.unlink(missing_ok=True)
(QW.DIR / "p0.answers.json").write_text(json.dumps({"answers": {"a": "כן"}}), encoding="utf-8")
T(100); assert QW.page_answers(now=200) == 1 and QW.page_answers(now=200 + 90000) == 0, QW.page_answers(now=200)
import usage_report as _U
assert "question page answers 3 (last 24 h)" in _U.line({"page_answers": 3}, 0) and "question page answers" not in _U.line({}, 0)
print("ok qwin #2562 ask_page switch and page-answer count")

# ---------- #3303: no automatic page restart with ask_page=false; never a browser tab on a restart; the page survives a watchdog restart ----------
QW.save_chat({}); sp.envs.clear()
# (1) ask_page = true: the first page may open a tab; an automatic restart (dead page) opens none
R.CFG["ask_page"] = True
fresh(1); T(0); assert asked() == ["p0"] and not (sp.envs[0] or {}).get("ASK_NO_BROWSER"), sp.envs
sp.live.clear(); T(61); assert len(sp.cmds) == 2 and sp.envs[1] == {"ASK_NO_BROWSER": "1"}, ("restart must not open a tab", sp.envs)
# a question opens at most one tab: more ticks start nothing new
T(62); T(63); assert len(sp.cmds) == 2
# by hand the page comes back with a tab
sp.live.clear(); assert QW.page_cmd("p0", now=500)[0] == 0 and not (sp.envs[-1] or {}).get("ASK_NO_BROWSER"), sp.envs
# (2) ask_page = true: a running page survives a watchdog self-restart (new process, same state file): nothing started, nothing killed
n = len(sp.cmds); killed = len(sp.killed); T(600); T(700)
assert len(sp.cmds) == n and len(sp.killed) == killed and sp.live, "a live page is left alone"
import slack_io as _SIO
assert _SIO.detach_flags("nt")[0] & 0x01000000, "page process breaks away from the watchdog job on Windows"
# (3) ask_page = false: an existing entry (dead page) is never started or restarted, by any path
R.CFG["ask_page"] = True; fresh(1); T(0); assert len(sp.cmds) >= 1
R.CFG["ask_page"] = False; n = len(sp.cmds); sp.live.clear()
for t in (61, 400, 2000, 90000): T(t)
assert len(sp.cmds) == n, "ask_page=false: no restart"
e = QW.load()["p0"]; e["answered"] = True; e["answered_at"] = 0; QW.save({"p0": e}); T(100000)
assert len(sp.cmds) == n, "ask_page=false: no 'answered but still open' restart"
assert QW.answer("p0", "כן").get("answered"), "console/chat answer still works"
R.CFG["ask_page"] = True
print("ok qwin #3303 ask_page=false never restarts; restart opens no tab")
