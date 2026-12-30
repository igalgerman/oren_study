"""#220/#803/#875 owner questions with fakes: an answer is relayed (record on the issue, ANSWERED, orchestrator, cloud worker), the chat with the inspector, the console mirror.
#875: no PC page, no question window, no phone push: the tick opens nothing.
Run: python3 tools/runner/test_qwin.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import fakegh; fakegh.install()   # #1161: never the real gh
import json, re, sys, tempfile, time, types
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
QW._hc, QW._run = h.hc, h.run

qs = [{"key": f"k{i}", "window": f"#{i}", "source": src, "text": f"שאלה {i}?", "url": f"u{i}"}
      for i, src in [(1, "issue-1"), (2, "review-2"), (3, "remote-3"), (4, "intake-4"), (5, "orchestrator")]]
qs[4]["window"] = "orchestrator"
opened = [dict(q) for q in qs]
OQ.open_list = lambda gh=None: [dict(q) for q in opened]

# #875: the tick opens NOTHING: no page process, no window, no phone push line; it only keeps the chat answers (and drops the entry of a question that is gone)
for gone in ("start_page", "page_data", "page_cmd", "push_message", "push_text", "check_pushes", "plan", "nopush", "ASK", "_spawn", "pin", "close_window", "keep_page_alive"):
    assert not hasattr(QW, gone), f"#875: qwin.{gone} is deleted"
h.status = {"inbox": "idle", "orchestrator": "idle"}
QW.tick(h.ts(), now=1000); QW.tick(h.ts(), now=1060)
assert not any(a[0] in ("run", "kill", "rm") for a in h.calls), h.calls                       # no window, no process
assert not [s for s in h.sent if "PushNotification" in s[1] or "PHONE PUSH" in s[1]], h.sent   # no phone push, whoever is idle
assert not (tmp / "questions").exists() and sorted(QW.load()) == ["k1", "k2", "k3", "k4", "k5"], QW.load()   # no page files; every open question has its entry
opened.pop(0); QW.tick(h.ts(), now=1300)
assert "k1" not in QW.load() and "k2" in QW.load(), QW.load()                                 # a question that is gone is forgotten
_ol = OQ.open_list; OQ.open_list = lambda gh=None: None; _lg, QW.log = QW.log, lambda m: _lgs.append(m); _lgs = []
QW.tick(h.ts(), now=1400); OQ.open_list = _ol; QW.log = _lg
assert "k2" in QW.load() and any("open list" in l for l in _lgs), (QW.load(), _lgs)           # #2096: an unreadable list changes nothing, the cause is logged
print("ok qwin #875 the tick opens nothing")

# ---- answer relayed: issue + questions issue + orchestrator; a cloud worker gets it in its session ----
gh_calls, marked, remote_sent = [], [], []
QW._gh = lambda *a, **kw: (gh_calls.append(a), (0, json.dumps({"comments": [{"body": "Running in a cloud session: https://claude.ai/code/session_01ABC"}]})))[1]
OQ.mark_answered = lambda key, answer="", gh=None: (marked.append((key, answer)), True)[1]
QW._send_remote = lambda s, t, n=None: (remote_sent.append((s, t)), {"ok": True})[1]
h.sent.clear()
d = QW.answer("k3", "ירוק")
assert d == {"issue": True, "answered": True, "remote": True}, d
assert QW.load()["k3"]["answered"] is True                                          # remembered for owner_q.answered_elsewhere
assert any(a[:3] == ("issue", "comment", "3") and "ירוק" in a[-1] for a in gh_calls), gh_calls
assert marked == [("k3", "ירוק")]
assert remote_sent and remote_sent[0][0] == "session_01ABC" and "ירוק" in remote_sent[0][1]
assert any(s[0] == "orchestrator" and "ירוק" in s[1] for s in h.sent), h.sent
# a local window's answer: the orchestrator relays it (no remote send)
remote_sent.clear(); h.sent.clear()
QW.answer("k2", "1")
assert not remote_sent and any(s[0] == "orchestrator" and "review-2" in s[1] for s in h.sent)
print("ok qwin answer relayed")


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

# #696 an alert note (ai-observer) is a NOTICE: nothing to answer, no entry; a real question has its entry
logged = []; QW.log = logged.append
alert = "התראה: המשימה השעתית לא רצה.\nהתחבר מחדש ל-claude.ai/code ואז Scheduled, ההמשך ממשיך בינתיים."
opened[:] = [{"key": "a1", "window": "ai-observer-5", "source": "ai-observer-5", "text": alert, "url": "u"},
             {"key": "q1", "window": "#41", "source": "issue-41", "text": "איזה צבע? 1) ירוק 2) כחול", "url": "u"}]
QW.STATE = tmp / "qwin10.json"; QW.tick(h.ts(), now=100000)
assert sorted(QW.load()) == ["q1"], QW.load()
assert QW.headline(opened[1])[:2] == ("איזה צבע?", ["ירוק", "כחול"]), QW.headline(opened[1])    # the console card still shows the options
QW.log = lambda m: None
print("ok qwin #696 alert is a notice")

# a reply that is a question back is never an answer (console or chat): relayed, no record, no gate, the question stays open
posted = []; _ap, _mk0, _ol0 = QW._app_post, OQ.mark_answered, QW.STATE; QW._app_post = lambda n, t: posted.append((n, t)) or True
qb_marked = []; OQ.mark_answered = lambda key, ans="", gh=None: qb_marked.append(key) or True
opened[:] = [{"key": "p0", "window": "#900", "source": "issue-900", "text": "שאלה? 1) כן 2) לא"}]
QW.STATE = tmp / "qwin11.json"; QW.tick(h.ts(), now=1)
for qb in ["למה צריך את זה?", "Why do we need this?", "מה זה אומר?"]:
    h.sent.clear(); res = QW.answer("p0", qb)
    assert res == {"question_back": True} and not posted and not qb_marked, (qb, res, posted, qb_marked)
    assert any("FOLLOW-UP QUESTION" in m and qb in m for _, m in h.sent), h.sent
    assert not QW.load()["p0"].get("answered")
assert QW.question_back("2?", "מה? 1) כן 2) לא") is False and QW.question_back("Yes?", "ok? 1) Yes 2) No") is False
assert QW.question_back("כן", "x? 1) כן 2) לא") is False and QW.question_back("למה?", "x? 1) כן 2) לא") is True
assert QW.answer("p0", "כן").get("answered") and qb_marked == ["p0"] and posted and QW.load()["p0"]["answered"], (qb_marked, posted)   # a real answer still counts
QW._app_post, OQ.mark_answered, QW.STATE = _ap, _mk0, _ol0
print("ok qwin #894 a question back is never an answer")



R.CFG["console_answers"] = False                                  # #971: the card safeguard is tested apart; here the #803 rules
pushes = []; QW.OP.send = lambda t, silent=False: pushes.append(t) or 1; sent = lambda: [{"text": t} for t in pushes]   # #896: owner pushes (console notice / phone), never Telegram
# #803 the third channel: the chat with the inspector. is_inspector (pure), chat-answer refusals, the bot record, the owner push
# in force at once (#1360), late `בטל` = plain text, retry of a missing marker, a console answer that wins.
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
if sys.platform.startswith("linux"): assert QW.chain_pids()[0] == os.getpid() and QW._chain_info()[0][1]["ppid"] == os.getppid()      # #5318: the real chain from /proc
assert len(QW.walk_chain(1, {1: {"ppid": 10, "ctime": 900}, 10: {"ppid": 0, "ctime": 900}}.get, same_tick=True)) == 2      # Linux: same clock tick
assert len(QW.walk_chain(1, {1: {"ppid": 10, "ctime": 900}, 10: {"ppid": 0, "ctime": 901}}.get, same_tick=True)) == 1      # a later parent still ends it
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
def ca(*a):
    """#4959: chat-answer, then the next watchdog loop (qwin tick: the queued GitHub posts and the relay) when it was recorded"""
    r = QW.chat_answer(*a)
    if r[0] == 0: QW.tick(h7.ts(), now=time.time())
    return r
# a refused chat-answer (another session): no gh call, non-zero, one log line, one owner push
key, t0 = scenario(); chain[0] = [5, 20, 1]
rc, msg = ca(key, "כן", "הוא אמר כן")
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
for q in (None, "", "  ", "x" * 501): assert ca(key, "כן", q)[0] != 0 and not g3.calls
assert QW.main(["chat-answer", key, "כן"]) != 0 and QW.main(["answer", key, "כן"]) == 2     # no --quote; the old `answer` CLI refuses
assert not marked and not g3.calls
# accepted: exactly one bot record + final marker per issue (asking issue + the gated one), redacted quote
QW.R.SECRETS.append("SeCrEtToKeN")
assert ca(key, "כן", "הוא אמר כן SeCrEtToKeN")[0] == 0
for i in (61, 62):
    assert len(BODY(i)) == 2 and "via=inspector-chat" in BODY(i)[0] and "הוא אמר כן ***" in BODY(i)[0] and "SeCrEtToKeN" not in BODY(i)[0], BODY(i)   # record + final marker (#1360)
    assert OQ.record_answer(BODY(i)[0]) is None                                              # never an old-style answer record
# #1360: in force at once: final marker on both issues, ANSWERED, relay, ✓ - no waiting period, no undo, no confirmation message
assert all(any(f"owner-answer-final:{key}" in b for b in BODY(i)) for i in (61, 62)), BODY(62)
assert marked == [(key, "כן")] and [s for s in h7.sent if "OWNER ANSWERED" in s[1]], (marked, h7.sent)
assert not sent() and not conf(), sent()                  # #896: no confirmation message of any kind
assert not any("OWNER ANSWER (question window" in b for i in (61, 62) for b in BODY(i))      # no second record: the chat record + final marker are it
n_final = sum(f"owner-answer-final:{key}" in b for b in BODY(61)); QW.tick(h7.ts(), now=t0 + 60); QW.tick(h7.ts(), now=t0 + 900)
assert sum(f"owner-answer-final:{key}" in b for b in BODY(61)) == n_final == 1 and marked == [(key, "כן")], "the tick adds nothing"
# a late `בטל` is just a plain message: no undo record, the answer stays
QW.tick(h7.ts(), now=t0 + 1000)
assert not any("undo" in b for i in (61, 62) for b in BODY(i)) and marked == [(key, "כן")]
# a recorded chat answer whose final marker could not be written is finished by the tick (retry)
key, t0 = scenario(); _real_fin = QW.finalize; QW.finalize = lambda *a, **k: None
QW.chat_answer(key, "כן", "כן"); QW.finalize = _real_fin; OQ.flush_answers(g3, [key])      # flush_pending posted the record; its final marker never got queued
assert not marked and not any("final" in b for b in BODY(61)); QW.tick(h7.ts(), now=t0 + 5)
assert marked == [(key, "כן")] and any(f"owner-answer-final:{key}" in b for b in BODY(61))
# a console answer wins when it came first: the question is answered, a chat answer for it is refused (no open question)
key, t0 = scenario(); QW.answer(key, "לא", via="console"); assert marked == [(key, "לא")], marked
opened.clear(); assert ca(key, "כן", "כן")[0] != 0 and marked == [(key, "לא")] and not any("final" in b for b in BODY(61))
# note of PR #2099: the open list unreadable and no watchdog entry -> exit 2 "unreadable, retry", never "no open question"
key, t0 = scenario(); QW.STATE.unlink(missing_ok=True); _ol2 = OQ.open_list; OQ.open_list = lambda gh=None: None    # no watchdog entry either
try: rc, msg = ca(key, "כן", "הוא אמר כן")
finally: OQ.open_list = _ol2
assert rc == 2 and msg.startswith("unreadable, retry"), (rc, msg)
# #2229 / #4959: GitHub slow (every call waits until the budget ends, then fails). chat-answer reads the open list once within FG_BUDGET_S (a cached list
# needs no call; unreadable -> the watchdog's own entry), posts nothing itself, and returns with the answer in force (the local record opens the gate);
# the next watchdog loop (flush_pending, then qwin.tick -> chat_flush) posts and relays.
import ghcache as GC
class Slow:
    """a fake GitHub that, like ghcache.call, waits 60 s per call but never past the active quick() deadline; every call fails (rc 1)"""
    def __init__(self): self.now = 0.0
    def wait(self):
        left = GC.quick_left(); self.now += 60 if left is None else min(60, left); return False
_real_clock, _real_pa, _real_ol, _real_mk = GC._clock, OQ.post_app, OQ.open_list, OQ.mark_answered
def slow_on(sl, ol_calls, read_ok=True):
    GC._clock = lambda: sl.now
    OQ.post_app = lambda n, text, gh=None: sl.wait()
    OQ.mark_answered = lambda *a, **k: (sl.wait(), False)[1]
    OQ.open_list = lambda gh=None: (ol_calls.append(1), sl.wait(), [dict(q) for q in opened] if read_ok else None)[2]
def slow_off(): GC._clock, OQ.post_app, OQ.open_list, OQ.mark_answered = _real_clock, _real_pa, _real_ol, _real_mk
qcard = lambda k, n=61, gates=(62,): {"body": OQ.body(k, f"#{n}", "כן או לא?", gates=gates, he="כן או לא?"), "author": {"login": "igalgerman"}, "reactionGroups": []}
for read_ok in (True, False):                       # the open-list read works (slowly) / is refused: then the watchdog's entry says where the record goes
    key, t0 = scenario(); sl, ol_calls = Slow(), []
    slow_on(sl, ol_calls, read_ok); wall = time.time()
    try: rc, msg = QW.chat_answer(key, "כן", "הוא אמר כן")
    finally: slow_off()
    assert time.time() - wall < 5 and sl.now <= QW.FG_BUDGET_S, f"chat_answer waited {sl.now} s on a slow GitHub (read_ok={read_ok})"
    assert rc == 0 and "queued" in msg and len(ol_calls) == 1, (rc, msg, ol_calls, sl.now)              # one read in the foreground, no post
    assert not marked and not g3.calls and not [s for s in h7.sent if "OWNER ANSWERED" in s[1]], (marked, g3.calls)   # no post, no relay here: the watchdog does them
    q = [p for p in OQ._state().get("pending_answers", []) if key in p["text"]]
    assert {p["n"] for p in q if f"owner-answer:{key}" in p["text"]} == {61, 62} and {p["n"] for p in q if QW.FINAL(key) in p["text"]} == {61, 62}, q
    lc = OQ.local_chat()[key]; assert lc["final"] and lc["relay"] == "due", lc
    assert OQ.gate(61, [], [qcard(key)], OQ.local_chat()) and OQ.gate(62, [], [qcard(key)], OQ.local_chat()), "the local record opens the gate at once (#2634)"
# the tick never drops the local record while its GitHub posts wait in the queue (a queued key is not in the open list); App down: nothing posted
_ok_app = [False]; OQ.post_app = lambda n, text, gh=None: _ok_app[0] and _real_pa(n, text, gh)
saved = opened[:]; opened.clear(); QW.tick(h7.ts(), now=t0 + 60)
assert key in OQ.local_chat() and OQ.gate(61, [], [qcard(key)], OQ.local_chat()) and key in OQ.queued_keys(), "kept while queued"
assert marked == [(key, "כן")] and OQ.local_chat()[key]["relay"] == "done", (marked, OQ.local_chat()[key])   # the tick does the relay (ANSWERED, orchestrator) even while the App cannot post
assert (QW.load().get(key) or {}).get("answered") and OQ.answered_elsewhere(key), QW.load()                # #4973: the tick's own save never drops the answered entry the relay wrote
# the next loop (flush_pending, then the qwin tick) posts the records then the final markers, oldest first, as the App
_ok_app[0] = True; QW.chat_flush([key]); OQ.post_app = _real_pa
for i in (61, 62): assert [("via=inspector-chat" in b, QW.FINAL(key) in b) for b in BODY(i)] == [(True, False), (False, True)], BODY(i)
assert key not in OQ.queued_keys() and marked == [(key, "כן")], marked                                    # relayed once
QW.tick(h7.ts(), now=t0 + 120); assert key not in OQ.local_chat(), "posted, relayed, no longer open: the local record is dropped (the GitHub record keeps the gate)"
opened[:] = saved
# #4959: six answers in ONE call with GitHub slow: one inspector check, one open-list read, well under 15 s; then the tick posts and relays all six
N[0] += 1; t0 = 300000 + N[0] * 10000; keys6 = [f"{0xfeed00000000 + N[0] * 16 + i:012x}" for i in range(6)]
QW.STATE, QW.CHAT_STATE = tmp / f"qw-six{N[0]}.json", tmp / f"six{N[0]}.json"; OQ.CHAT_STATE = QW.CHAT_STATE
g3.c.clear(); marked.clear(); h7.sent.clear()
opened[:] = [{"key": k, "window": f"#{71 + i}", "source": f"issue-{71 + i}", "text": "כן או לא? 1) כן 2) לא", "url": "u"} for i, k in enumerate(keys6)]
QW.tick(h7.ts(), now=t0); g3.calls.clear()
checks = []; _lt = QW.live_terminals; QW.live_terminals = lambda: (checks.append(1), [INS, other])[1]
sl, ol_calls = Slow(), []; slow_on(sl, ol_calls); wall = time.time()
try: rc, msg = QW.chat_answer(",".join(keys6), "כן", "כן לכולן")
finally: slow_off(); QW.live_terminals = _lt
assert rc == 0 and msg.count("recorded") == 6 and time.time() - wall < 15 and sl.now <= QW.FG_BUDGET_S, (rc, msg, sl.now)
assert checks == [1] and len(ol_calls) == 1 and not g3.calls and not marked, (checks, ol_calls, g3.calls)     # one check, one read, nothing posted
QW.tick(h7.ts(), now=t0 + 60)
assert all(any(f"owner-answer:{k}" in b for b in BODY(71 + i)) and any(QW.FINAL(k) in b for b in BODY(71 + i)) for i, k in enumerate(keys6)), g3.c
assert sorted(marked) == sorted((k, "כן") for k in keys6), marked
assert QW.main(["chat-answer", "", "כן", "--quote", "q"]) == 2                                           # no key
OQ.open_list = lambda gh=None: [dict(q) for q in opened]
print("ok qwin #803 inspector chat channel")

# ---------- #872: console mirror (fake HTTP) ----------
import console_mirror as CM
import card_push; card_push.tick = lambda *a, **k: []             # #3425: card_push (10-min notice) has its own test; this section checks the mirror's own calls
REAL_ANSWER = QW.answer                                           # #971: the mirror section replaces QW.answer by a fake
os.environ["PRIVATE_NAMES"] = "Zorvak"; os.environ["PRIVATE_NAMES_FILE"] = str(tmp / "none.txt")   # #971: the push is scrubbed and refused without a names list
CM.STATE = tmp / "console_mirror.json"; CM.log = lambda m: None
CM.CONF = tmp / "console.json"; CM.CONF.write_text(json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk"}))
Q1 = {"key": "aaaaaaaaaaaa", "window": "#5", "source": "issue-5", "text": "לאשר? 1) כן (מומלץ) 2) לא", "gates": [5], "at": "2026-11-28T10:00:00Z"}
NOTE = {"key": "bbbbbbbbbbbb", "window": "ai-observer", "source": "ai-observer", "text": "PR #7 waits for your merge", "gates": [], "at": ""}
class FakeNet:
    def __init__(self): self.calls, self.fail, self.rows = [], False, []
    def __call__(self, method, url, key, body=None):
        if "/api/console/questions?state=open" in url: return 200, {"questions": []}   # #1619: the every-tick open-rows read of close_gone is not a push
        if "/api/console/later" in url: return 200, {"later": []}      # #4443: the later list is a read-only GET each tick, not a push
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
assert q[3]["options"] == ["כן (מומלץ)", "לא"] and q[3]["recommended"] == "כן (מומלץ)" and q[3]["text_he"] and q[3]["asked_at"] > 0, q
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
# #3419: the answers read is lite (no merge cards / why texts) and asks only for answers newer than the last good pull minus 24 h
_urls = []; _h = CM.http
CM.http = lambda m, u, k, b=None: (_urls.append(u), _h(m, u, k, b))[1]
_st = CM._load(); _st.pop("pull_ok", None); CM._save(_st); _clock, CM.time = CM.time, types.SimpleNamespace(time=lambda: 2_000_000.0)       # #3854: a fixed clock for pull_ok
CM.tick(now=1210, answers=True)
assert any("state=answered&lite=1&since=0" in u for u in _urls), _urls          # no good pull yet: everything
_urls.clear(); CM.tick(now=1220, answers=True)
_sn = [int(u.split("since=")[1]) for u in _urls if "state=answered" in u]
assert _sn == [(2_000_000 - 86_400) * 1000], _sn         # after a good pull: its time minus 24 h
CM.http, CM.time = _h, _clock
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

# #5701: a free-text answer to a gate card goes to the orchestrator as an unclear answer and opens nothing; a yes, a no and a card option are clear
_told = lambda: [x[1] for x in h7.sent if "OWNER ANSWERED" in x[1]]
_rec = lambda i: [{"body": b, "author": {"login": "oren-study-bot"}} for b in BODY(i)]
_state57 = lambda key: OQ.merge_state(62, _rec(62), [{"body": OQ.body(key, "#61", "q", gates=[62]), "author": {"login": "igalgerman"}}])
for _say, _unclear, _want, _text in (("עזוב את זה", True, "closed", None), ("what about later", True, "closed", None), ("do not merge", True, "closed", None), ("כן", False, "open", None), ("לא", False, "closed", None),
                                     ("כחול", False, "open", "איזה צבע? 1) אדום 2) כחול"), ("ירוק", True, "closed", "איזה צבע? 1) אדום 2) כחול")):
    for _how in ("console", "chat"):
        key, t0 = scenario(_text) if _text else scenario()
        QW.answer(key, _say, via="console") if _how == "console" else ca(key, _say, "his words")
        assert len(_told()) == 1 and ("UNCLEAR ANSWER" in _told()[0]) == _unclear and _say in _told()[0], (_how, _say, _told())
        assert not _unclear or "#62" in _told()[0] and "Unpark" not in _told()[0], _told()
        assert _state57(key) == _want, (_how, _say, BODY(62))
key, t0 = scenario(__import__("merge_ok").question(7, "a" * 40, "t", "PASS", "o/r")); QW.answer(key, "do not merge", via="console")
assert "UNCLEAR ANSWER" in _told()[0] and f"chat-answer {key}" in _told()[0] and "--gates" not in _told()[0], ("a merge card: his clear yes goes on the same card", _told())
# a) an answer tapped on the chat card: one App record per issue (via chat-card), the gate opens; no message of any kind (#896)
key, t0 = scenario(); pushes.clear()
done = QW.answer(key, "כן", via="chat-card")
assert not sent(), sent()
assert "telegram" not in done and not done.get("stopped") and marked == [(key, "כן")], (done, marked)
for i in (61, 62): assert len(BODY(i)) == 1 and "via chat-card" in BODY(i)[0] and f"<!-- owner-answer:{key} -->" in BODY(i)[0], BODY(i)
qc = {"body": OQ.body(key, "#61", "כן או לא?", gates=(62,), he="כן או לא?"), "author": {"login": "igalgerman"}, "reactionGroups": []}
assert OQ.gate(62, g3.c[62], [qc]) == ["כן"] and OQ.gate(61, g3.c[61], [qc]) == ["כן"], "owner_q gate opens (exit 0) on the asking and the gated issue"
# the same question answered on the console: still no message anywhere (#896)
key, t0 = scenario(); pushes.clear(); QW.answer(key, "לא")
assert not sent(), sent()

# b) #1360: a chat answer is in force at once whatever console_answers says (no card, no console.json, no waiting period)
R.CFG["console_answers"] = True
_conf_json = CM.CONF.read_text(); CM.CONF.unlink()
key, t0 = scenario(); ca(key, "כן", "הוא אמר כן")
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
key, t0 = scenario(); ca(key, "כן", "Zorvak אמר כן")
opened[0]["text"] = "Zorvak רוצה? 1) כן 2) לא"; net2.calls.clear(); _ae, OQ.answered_elsewhere = OQ.answered_elsewhere, lambda k: False   # #4083: an answered card is not mirrored; this part is about the scrubbed text of a card that is
assert CM.tick(now=t0 + 110, answers=True) is False
assert not net2.posts("/api/console/pending") and not [c for c in net2.calls if "/pending" in c[1]], net2.calls
assert "Zorvak" not in json.dumps(net2.posts("/api/console/question")[0][3], ensure_ascii=False)         # the question text is scrubbed
OQ.answered_elsewhere = _ae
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
import merge_ok as MOK; MOK.CARD_ONLY = lambda pr: ""      # #6493: tested in test_6493_owner_gate.py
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
R.ISSUE_LABELS = lambda n, log=None: []                   # #6529: issues 61 + 62 have no task gate (unreadable = a standing approval opens nothing)
MOK.pr_live = lambda pr, repo=None: None                  # #3358: the PR cannot be read -> nothing is refused here (the gate still checks the head at merge)
for cr in (False, True):                                  # #1360: in force at once, whatever console_answers says
    R.CFG["console_answers"] = cr
    # 1) a chat OK opens the gate for exactly that head at once (no card, no waiting), not for another
    key, t0 = mo_scenario()
    assert mo_gate(HEAD1) == "closed", "before the answer: closed"
    assert ca(key, MOK.OK, "כן, תמזג")[0] == 0
    assert marked == [(key, MOK.OK)] and all(any(f"owner-answer-final:{key}" in b for b in BODY(i)) for i in (61, 62)), (marked, BODY(61))
    assert mo_gate(HEAD1) == "open", "a chat OK in force at once opens the gate for every issue of the PR head"
    assert mo_gate(HEAD2) == "closed", "an older/newer head is a different question: closed"
    assert OQ.main(["gate", "61"]) in (0, 1)              # CLI path still runs
# 2) the 'not now' option is recorded but never opens the gate
key, t0 = mo_scenario(); assert ca(key, MOK.LATER, "לא עכשיו")[0] == 0
assert marked == [(key, MOK.LATER)] and mo_gate(HEAD1) == "closed"
assert f"7:{HEAD1}" in MOK.noted_refusals(), "#3935: a chat 'not now' is noted like a console answer: no reminder, no new card for this head"
# 3) a record not written by the App bot never opens it (the same comments, authored by the owner login)
key, t0 = mo_scenario(); ca(key, MOK.OK, "כן")
forged = {n: [{**c, "author": {"login": "igalgerman"}} for c in g3.c[n]] for n in (61, 62)}
OQ.CHAT_STATE.write_text("{}", encoding="utf-8")   # #2780: the local chat record is the real answer (#2634), not a forgery: leave it out here
assert mo_gate(HEAD1, comments=forged) == "closed", "records not written by the App bot"
# a plain comment (any author) that says OK, or an agent's own text, is never an answer
plain = {n: [{"body": MOK.OK, "author": {"login": a}, "reactionGroups": []} for a in ("igalgerman", "oren-study-bot")] for n in (61, 62)}
assert mo_gate(HEAD1, comments=plain) == "closed", "free comment text never counts"
# 4) chat-answer for a merge-ok question accepts only the two option strings; anything else is refused naming both, nothing is written
key, t0 = mo_scenario()
for bad in ("כן", "מאשר", "approved", MOK.OK + " ", "1", "מאשר מיזוג, אבל רק אחרי X"):
    g3.calls.clear(); rc, msg = ca(key, bad, "הוא אמר כן")
    if bad == MOK.OK + " ": assert rc == 0, "surrounding whitespace is trimmed to the exact option"; g3.c.clear(); continue
    assert rc != 0 and MOK.OK in msg and MOK.LATER in msg and not g3.calls and not g3.c, (bad, rc, msg)
key, t0 = mo_scenario(); assert ca(key, MOK.LATER, "q")[0] == 0 and any("owner-answer:" in b and f"{MOK.LATER}" in b for b in BODY(61))
# a normal (non merge-ok) question still takes free text
key, t0 = scenario(); assert ca(key, "בכל זאת כך", "q")[0] == 0
# 5) a chat answer for a question that is not open (another head's, or one answered elsewhere) is refused: exact question only
key, t0 = mo_scenario(); opened.clear(); g3.calls.clear()
assert ca(key, MOK.OK, "כן")[0] != 0 and not g3.calls and mo_gate(HEAD1) == "closed"
# 5b) #3358: a merge-OK card that is moot (PR merged, closed, or head moved) is refused with a plain line; nothing is written
for live, word in ((("MERGED", HEAD1), "merged"), (("CLOSED", HEAD1), "closed"), (("OPEN", HEAD2), HEAD2[:7])):
    for ans in (MOK.OK, MOK.LATER):
        key, t0 = mo_scenario(); g3.calls.clear(); calls = []
        MOK.pr_live = lambda pr, repo=None, live=live: (calls.append(pr), live)[1]
        rc, msg = ca(key, ans, "כן")
        assert rc != 0 and word in msg and not g3.calls and not marked and len(calls) == 1 and mo_gate(HEAD1) == "closed", (live, ans, rc, msg, calls)
MOK.pr_live = lambda pr, repo=None: ("OPEN", HEAD1)       # live and same head: recorded as before
key, t0 = mo_scenario(); assert ca(key, MOK.OK, "כן")[0] == 0 and mo_gate(HEAD1) == "open"
MOK.pr_live = lambda pr, repo=None: None                  # unreadable: never a guess, recorded (the merge gate checks the head)
key, t0 = mo_scenario(); assert ca(key, MOK.OK, "כן")[0] == 0
# 5c) #4959: the moot check takes the PR state from the shared status cache first (no live read, no wait); a cache miss falls back to merge_ok.pr_live
_gca = R.ghcache.answer
for live, word in ((("MERGED", HEAD1), "merged"), (("OPEN", HEAD2), HEAD2[:7])):
    key, t0 = mo_scenario(); calls, asked = [], []
    MOK.pr_live = lambda pr, repo=None: (calls.append(pr), None)[1]
    R.ghcache.answer = lambda cmd, now=None, max_age=None, live=live: (asked.append((cmd, max_age)), (0, json.dumps({"state": live[0], "headRefOid": live[1]})) if cmd[1:3] == ["pr", "view"] else None)[1]
    try: rc, msg = ca(key, MOK.OK, "כן")
    finally: R.ghcache.answer = _gca
    assert rc != 0 and word in msg and not calls and not marked and asked[0][1] == QW.CACHE_OK_S and "7" in asked[0][0], (live, rc, msg, calls, asked)
R.ghcache.answer = lambda cmd, now=None, max_age=None: (0, json.dumps({"state": "OPEN", "headRefOid": HEAD1})) if cmd[1:3] == ["pr", "view"] else None
try: key, t0 = mo_scenario(); assert ca(key, MOK.OK, "כן")[0] == 0 and mo_gate(HEAD1) == "open"     # cached, live, same head: recorded, the gate opens
finally: R.ghcache.answer = _gca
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
    assert ca(key, MOK.OK, "כן, תמזג")[0] == 0
    assert marked == [(key, MOK.OK)] and mo_gate(HEAD1) == "open" and QW.load_chat()[key]["answer"] == MOK.OK, (legacy, marked)
R.CFG["console_answers"] = False
print("ok qwin #1299 merge-ok chat answer")

# ---------- #875: a merge-OK question while the console is down: answered in the inspector chat ONLY (replaces the PC page fallback of #1301) ----------
import time as _t
iso = lambda t: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))
CONF_OK = json.dumps({"url": "https://c.test", "push_key": "pk", "read_key": "rk"})
CM.CONF.write_text(CONF_OK); CM.http = net2; net2.fail = False; net2.prows = []; net2.rows = []
def mo4(head=HEAD1):
    """a merge-ok question for `head` asked at t0; fresh state; -> key, t0 (epoch seconds)"""
    N[0] += 1; t0 = 1_800_000_000 + N[0] * 100_000
    key, text = mo_question(head)
    QW.STATE, QW.CHAT_STATE = tmp / f"qw-m4{N[0]}.json", tmp / f"m4{N[0]}.json"; OQ.CHAT_STATE = QW.CHAT_STATE; CM.STATE = tmp / f"cm4{N[0]}.json"
    g3.c.clear(); g3.calls.clear(); pushes.clear(); marked.clear(); h7.sent.clear(); h7.calls.clear(); net2.calls.clear()
    CM.CONF.write_text(CONF_OK); R.CFG["console_answers"] = True; net2.fail = False
    opened[:] = [{"key": key, "window": "#61", "source": "#61", "text": text, "gates": [61, 62], "url": "u", "at": iso(t0)}]
    return key, t0
def nothing_opened(key):
    """no page file, no process, no window, no message, no phone push, no reminder"""
    assert not (tmp / "questions").exists() and not any(a[0] in ("run", "kill", "rm") for a in h7.calls), h7.calls
    assert not sent(), sent()
    assert not [s for s in h7.sent if key in s[1] or "PushNotification" in s[1]], h7.sent
def down_noconf(key, t0): CM.CONF.unlink(); return t0 + 60
def down_off(key, t0): R.CFG["console_answers"] = False; return t0 + 60
def down_stuck(key, t0): net2.fail = True; CM.tick(now=t0 + 5, answers=True); return t0 + 1800      # the mirror cannot reach the card for 30 min
for name, down in (("no console.json", down_noconf), ("answers off", down_off), ("30 min not on the card", down_stuck)):
    key, t0 = mo4(); now = down(key, t0)
    QW.tick(h7.ts(), now=now); QW.tick(h7.ts(), now=now + 60); QW.tick(h7.ts(), now=now + 7300)      # 2 h later too: no page, no reminder
    nothing_opened(key)
    assert mo_gate(HEAD1) == "closed", "an open question alone opens nothing"
    # the chat with the inspector is the way: exactly one of the two options, in force at once, for exactly that head
    for bad in ("כן", "approved", "מאשר מיזוג, אבל רק אחרי X"): assert ca(key, bad, "q")[0] != 0 and not marked, (name, bad)
    assert ca(key, MOK.OK, "כן, תמזג")[0] == 0 and marked == [(key, MOK.OK)], (name, marked)
    assert mo_gate(HEAD1) == "open" and mo_gate(HEAD2) == "closed", name
    nothing_opened(key)
# "not now" in the chat: recorded, the gate stays closed
key, t0 = mo4(); down_noconf(key, t0); assert ca(key, MOK.LATER, "לא עכשיו")[0] == 0
assert marked == [(key, MOK.LATER)] and mo_gate(HEAD1) == "closed"
# the console is available: card only, nothing opened however long it waits
key, t0 = mo4(); assert CM.tick(now=t0 + 5, answers=True) is False
for dt in (60, 1800, 7300, 90000): QW.tick(h7.ts(), now=t0 + dt)
nothing_opened(key); R.CFG["console_answers"] = False; CM.CONF.write_text(CONF_OK)
# #4488: the console is UP (conf ok, answers on, the mirror reaches the card): a chat OK from the live inspector terminal still counts, for exactly that head
key, t0 = mo4(); assert CM.tick(now=t0 + 5, answers=True) is False and R.CFG["console_answers"] and CM.CONF.exists()
assert mo_gate(HEAD1) == "closed"
assert ca(key, MOK.OK, "אני מאשר את המיזוג")[0] == 0 and marked == [(key, MOK.OK)], marked
assert mo_gate(HEAD1) == "open" and mo_gate(HEAD2) == "closed", "#4488: a chat OK with the console up opens the gate for its head only"
# ... but a record from any session that is not the inspector is refused, console up or down: nothing is written, the gate stays closed
for ch in ([99], []):
    key, t0 = mo4(); assert CM.tick(now=t0 + 5, answers=True) is False; chain[0] = ch; g3.calls.clear()
    rc, msg = ca(key, MOK.OK, "כן"); assert rc == 1 and "not the inspector" in msg and not marked and not g3.calls and mo_gate(HEAD1) == "closed", (ch, rc, msg)
chain[0] = [10]
# a question back is still no answer, console up too
key, t0 = mo4(); assert CM.tick(now=t0 + 5, answers=True) is False
assert ca(key, "מאשר מיזוג?", "q")[0] != 0 and not marked and mo_gate(HEAD1) == "closed"
# #4488: a standing approval for NAMED tasks (`chat-standing`): the live inspector only, his exact words, the issue numbers, the question; counts for a PR of those tasks with no card up (#6493)
OQ.STANDING_STATE = QW.STANDING_STATE = tmp / "standing.json"
QUE, MOK.TASK_STATE = "merge 61 and 62?", lambda n: "open"
def st_gate(cards=False):
    qcs = [{"body": OQ.body(mo_question(HEAD1)[0], "#61", mo_question(HEAD1)[1], gates=(61, 62)), "author": {"login": "igalgerman"}, "reactionGroups": []}] if cards else []
    return MOK.gate_state(7, HEAD1, [61, 62], read=lambda n: ([], qcs))
for ch in ([99], []):
    chain[0] = ch; rc, msg = QW.chat_standing("61,62", "approve 61 and 62", "", QUE); assert rc == 1 and not OQ.STANDING_STATE.exists(), (ch, rc, msg)
chain[0] = [10]
assert QW.chat_standing("61,62", "", "", QUE)[0] == 2 and QW.chat_standing("abc", "x", "", QUE)[0] == 2 and QW.chat_standing("", "x", "", QUE)[0] == 2 and QW.chat_standing("61", "x", "")[0] == 2, "needs issue numbers, his quote and the question"
assert not OQ.STANDING_STATE.exists()
key, t0 = mo4(); assert st_gate() == "closed"
assert QW.chat_standing("#61, 62", "approve 61 and 62 merges", "", QUE)[0] == 0
rec = json.loads(OQ.STANDING_STATE.read_text(encoding="utf-8"))[0]; assert rec["issues"] == [61, 62] and rec["quote"] == "approve 61 and 62 merges" and rec["at"], rec
assert st_gate() == "open" and st_gate(cards=True) == "closed", "his standing approval covers the named tasks (issues 61 + 62); a card that is up waits for his answer on it"
assert QW.chat_standing("61", "approve 61 only", "", QUE)[0] == 0 and st_gate() == "open", "an earlier record stays until revoked"
assert QW.chat_standing("62", "stop approving 62", "revoke")[0] == 0 and QW.chat_standing("61,62", "stop", "revoke")[0] == 0 and st_gate() == "closed", "revoked: closed again"
assert QW.chat_standing("61,62", "again 61 and 62", "", QUE)[0] == 0 and st_gate() == "open"
assert QW.main(["chat-standing", "61,62", "--quote", "the same", "--question", QUE]) == 0 and QW.main(["chat-standing", "61,62", "--quote", "undo", "--revoke"]) == 0 and st_gate() == "closed"
assert QW.main(["chat-standing", "61,62", "--bogus", "--quote", "q"]) == 2, "unknown flags are refused"
OQ.STANDING_STATE = QW.STANDING_STATE = OQ.R.RUNS / "qwin_standing.json"
R.CFG["console_answers"] = False; CM.CONF.write_text(CONF_OK)
# the refusal of a Tier R PR says where the owner answers: the card, or the chat with the inspector (no page)
assert "chat with the inspector" in MOK.refusal_hint("PR has label no-automerge") and "page" not in MOK.refusal_hint("PR has label no-automerge")
print("ok qwin #875 merge-ok while the console is down: the inspector chat only")


# ---- #905: a test-prefixed question is never planned as a page, and an owner question of a test window never reaches the owner ----
_tb = OQ.body(OQ.TEST_PREFIX + "0123456789"[:8], "#9", "QUESTION: did the page open?")
assert OQ.open_questions([{"body": _tb, "url": "u"}]) == [], "a test key is not open, so qwin plans no page for it"
print("ok qwin #905 test question keys are never open")

# ---------- #2096: two open questions, same gate, same text: one entry; answering one closes the other ----------
logs = []; QW.log = logs.append
QW.STATE = tmp / "qwin96.json"; QW.save({})
a = {"key": "d1", "window": "#2087", "source": "issue-2087", "text": "שאלה? 1) כן 2) לא", "gates": [2087], "at": "1"}; b = dict(a, key="d2", at="2", source="review-2087")
opened[:] = [a, b]; QW.tick(h.ts(), now=0); assert sorted(QW.load()) == ["d1"], QW.load()
marks = []
def _ma(key, ans="", gh=None): marks.append(key); return True
OQ.mark_answered = _ma
OQ.open_list = lambda gh=None: [dict(q) for q in opened if q["key"] not in marks]      # like the real one: an answered key drops out of the list
QW.answer("d1", "כן"); assert sorted(marks) == ["d1", "d2"], marks
marks.clear(); QW.answer("d2", "כן"); assert sorted(marks) == ["d1", "d2"], "either of the twins answers both"
print("ok qwin #2096 twins answered together")


# #3554: the inspector chat-answer check accepts the inspector in the old and the new title form only
P = QW.recover.RC_PREFIX
_ins = lambda nm, pid=10: {**INS, "foreground": {"argv": ["claude", "--remote-control", nm], "pid": pid}}
assert ok_i([10], [_ins(P + "inspector")]) and ok_i([10], [_ins(P + "inspector-1211-1530")])
assert not ok_i([10], [_ins(P + "inspector-next")]) and not ok_i([10], [_ins(P + "inbox-1211-1530")]) and not ok_i([10], [_ins(P + "inspector-12")])

# #4442: choices written with Hebrew letters still become buttons
assert QW.split_options("איזה? א) ירוק ב) כחול") == ("איזה?", ["ירוק", "כחול"]), QW.split_options("איזה? א) ירוק ב) כחול")
assert QW.split_options("איזה? (א) ירוק (ב) כחול (ג) אדום")[1] == ["ירוק", "כחול", "אדום"]
assert QW.split_options("איזה? ב) ירוק ג) כחול")[1] == [] and QW.split_options("סתם טקסט")[1] == []
assert QW.headline({"text": "שאלה? א. כן ב. לא"})[1] == ["כן", "לא"]
print("ok qwin #4442 Hebrew-letter choices give buttons")
# #4442 explanation boxes do not look like buttons (a side bar, not a rounded pill)
assert "border-inline-start:4px" in (Path(__file__).resolve().parents[1] / "console" / "console_part.js").read_text(encoding="utf-8").split(".bx{",1)[1][:120]
print("ok qwin #4442 boxes are not button-shaped")

# #4442 (2): choices one per line under the question, 'אפשרות א:' / 'option A:', trailing comma or semicolon
assert QW.headline({"text": "איזה צבע?\nא) ירוק,\nב) כחול;\nפרטים"})[:2] == ("איזה צבע?", ["ירוק", "כחול"]), QW.headline({"text": "איזה צבע?\nא) ירוק,\nב) כחול;\nפרטים"})
assert QW.headline({"text": "איזה צבע?\n1) ירוק\n2) כחול"})[1] == ["ירוק", "כחול"]
assert QW.headline({"text": "איזה צבע?\nאפשרות א: ירוק\nאפשרות ב: כחול"})[1] == ["ירוק", "כחול"]
assert QW.headline({"text": "Which?\nOption A: green\nOption B: blue"})[1] == ["green", "blue"]
assert QW.headline({"text": "איזה? 1) ירוק, 2) כחול;"})[1] == ["ירוק", "כחול"]
assert QW.headline({"text": "שאלה\nסתם פרט אחד\nעוד פרט"})[1] == []
print("ok qwin #4442 choices on separate lines, option A:, trailing punctuation")

# #4442 (2): a card with no parseable choices logs one warning line (no refusal)
import owner_q as _OQ4442
_seen = []; _old = _OQ4442._log; _OQ4442._log = _seen.append
try:
    _OQ4442.warn_no_choices("w", "שאלה בלי אפשרויות?", "k1"); _OQ4442.warn_no_choices("w", "איזה? 1) כן 2) לא", "k2")
finally: _OQ4442._log = _old
assert len(_seen) == 1 and "k1" in _seen[0] and "no parseable choices" in _seen[0], _seen
print("ok qwin #4442 no-choices card logs one warning")
