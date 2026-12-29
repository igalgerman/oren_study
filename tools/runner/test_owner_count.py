"""#5487 #5723 the daily count of owner asks and owner steps, with one alarm a day above the limit. Run: python3 tools/runner/test_owner_count.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar
from pathlib import Path
import owner_count as C

f = Path(tempfile.mkdtemp()) / "c.json"; sent = []
T = calendar.timegm((2026, 12, 23, 8, 0, 0))
note = lambda kind, key, now=T: C.note(kind, key, now=now, path=f, limit=3, keep="money", alarm=lambda day, text: sent.append((day, text)))
assert note("question", "a") == 1 and note("merge-ok", "b") == 2 and note("step", "c") == 3 and not sent, "at the limit: no alarm"
assert note("step", "c") == 3, "the same ask counts once"
assert note("step", "d") == 4 and len(sent) == 1, sent
assert sent[0][0] == "2026-12-23" and "4" in sent[0][1] and "limit 3" in sent[0][1] and "2 step" in sent[0][1], sent
assert note("step", "e") == 5 and len(sent) == 1, "one alarm a day"
assert note("step", "c", T + 86400) == 0, "an ask counted on an earlier day is not a new ask"
assert note("step", "z", T + 86400) == 1
rep = C.report(now=T + 86400, path=f, limit=3)
assert "2026-12-23: 5 (1 merge-ok, 1 question, 3 step) OVER LIMIT 3" in rep and "2026-12-24: 1 (1 step)" in rep, rep
# never raises: a state folder that cannot be written
assert C.note("step", "x", now=T, path=Path(__file__) / "no" / "c.json", limit=3) == 0
# #5723: ONE number for every kind of ask, limit 1 by default, faults listed
g = Path(tempfile.mkdtemp()) / "c.json"; got = []
def ask(kind, key, keep="", issue=None): return C.note(kind, key, now=T, path=g, keep=keep, issue=issue, alarm=lambda day, text: got.append((day, text)))
assert C.DEFAULT_LIMIT == 1 and C._limit(None) == 1, "config.toml: more than one a day alarms"
assert ask("question", "q1", "money") == 1 and not got, "one a day is inside the target"
assert ask("login", "lg1", "secret") == 2 and len(got) == 1, got
assert "lg1" not in got[0][1] and "q1" not in got[0][1] and "no fault" in got[0][1], ("owner-only kinds are no faults", got)
assert ask("script", "script:x.py", "settings") == 3 and len(got) == 1, "an owner-only ask adds no second message"
assert ask("merge-ok", "mk1", "") == 4 and len(got) == 2 and "merge-ok mk1" in got[1][1], got
assert ask("chat", "m1", "", issue=77) == 5 and "chat m1" in got[-1][1] and "merge-ok mk1" in got[-1][1], ("every fault of the day is listed", got)
assert ask("step", "s1", "judgment") == 6 and "step s1" in got[-1][1], "judgment is decided by the agents: a fault"
assert {d for d, _ in got} == {"2026-12-23"}, "one alarm a day: the same subject, repeated only to add a fault"
rep = C.report(now=T, path=g)
assert "6 (1 chat, 1 login, 1 merge-ok, 1 question, 1 script, 1 step) OVER LIMIT 1" in rep and "faults: mk1, m1, s1" in rep, rep
# each counted once: a chat line and a card about the same issue are one ask, in either order
assert ask("question", "q77", "secret", issue=77) == 6, "the card of a counted chat line"
assert ask("question", "q88", "money", issue=88) == 7 and ask("chat", "m2", "", issue=88) == 7, "the chat line of a counted card"
assert ask("question", "q88b", "money", issue=88) == 8, "two cards of one issue are two asks"
# #6356: each day's newest merge card decides whether the ask is a fault.
for issue in (None, 5600):
    h = Path(tempfile.mkdtemp()) / "c.json"
    assert C.note("merge-ok", "head1", T, path=h, issue=issue, pr=5560) == 1
    assert C.note("merge-ok", "head2", T, path=h, issue=issue, pr=5560, keep="secret") == 1
    assert "faults:" not in C.report(path=h)
    assert C.note("merge-ok", "head2b", T, path=h, issue=issue, pr=5560) == 1
    assert "faults: head2b" in C.report(path=h)
    # 22:00 UTC is already the next day in Israel.
    assert C.note("merge-ok", "head3", T + 14 * 3600, path=h, issue=issue, pr=5560) == 1
    assert "2026-12-24: 1 (1 merge-ok) faults: head3" in C.report(path=h)

# what makes an ask owner-only
assert [C.keep_of_text(t) for t in ("NEEDS OWNER: add the API key", "NEEDS OWNER: raise the paid limit", "NEEDS YOU: change the GitHub settings", "NEEDS OWNER: pick a button colour")] == ["secret", "money", "settings", ""]
assert C.keep_of_merge("סודות, מפתחות, כניסות או כסף") == "secret" and C.keep_of_merge("הוראות, הרשאות או הגדרות") == "settings" and C.keep_of_merge("קובץ של מנגנון המיזוג או תהליכי העבודה") == ""
assert C.of_step({"key": "k", "check": "cloud-login", "steps_he": []}) == ("login", "k", "secret")
assert C.of_step({"key": "k", "check": "login-days:github", "steps_he": []}) == ("login", "k", "secret")   # #5722 ask ahead of expiry
reg = [{"id": "12", "file": "12_x.py", "reason": "gate"}, {"id": "13", "file": "13_y.py", "reason": "re-creates a task"}]
assert C.of_step({"key": "k", "check": "script-done:12_x.py", "steps_he": []}, reg) == ("script", "script:12_x.py", "settings")
assert C.of_step({"key": "k", "check": "none:x", "steps_he": ["python tools/owner_run.py --only 13 --yes"]}, reg) == ("script", "script:13_y.py", "")
assert C.of_step({"key": "k", "check": "secret:ABC", "steps_he": []}, reg) == ("step", "k", "secret")
# #6512: build is where owner_todo add stores --keep on the card.
import owner_todo
h = Path(tempfile.mkdtemp()) / "c.json"
loud = []
card = owner_todo.build("infra", "o/repo", None, "Update the server",
                        "Run the command as root", no_check_why="Requires server access", keep="privacy")
legacy = {**card, "key": "legacy"}
del legacy["why"]
for item in (card, legacy):
    kind, key, keep = C.of_step(item)
    C.note(kind, key, T, path=h, limit=0, keep=keep, alarm=lambda day, text: loud.append(text))
    if item is card:
        assert keep == "privacy" and "no fault to fix" in loud[-1], loud
assert "step legacy" in loud[-1] and card["key"] not in loud[-1], loud
# the real senders: a chat line (msg.py), and the owner's script command (owner_run --cmd)
import msg, sys, contextlib, io
runs = Path(tempfile.mkdtemp())
hc = lambda *a, **k: (0, "")
msg.send("executor", "inspector", "ASK", "NEEDS OWNER: add the API key", runs=runs, hc=hc, now=T)
msg.send("executor", "inspector", "ASK", "NEEDS YOU: pick a colour", runs=runs, hc=hc, now=T)
msg.send("executor", "orchestrator", "ASK", "review this", runs=runs, hc=hc, now=T)
assert "2 (2 chat)" in C.report(now=T, path=runs / "owner_count.json"), C.report(now=T, path=runs / "owner_count.json")
sys.path.insert(0, str(C.HERE.parent)); import owner_run as OR, json
d = Path(tempfile.mkdtemp())
(d / "registry.json").write_text(json.dumps({"scripts": [{"id": "1", "file": "1_a.py", "kind": "owner-only", "reason": "secret", "status": "pending"}]}), encoding="utf-8")
counted = []
with contextlib.redirect_stdout(io.StringIO()):
    assert OR.give("1", registry=d / "registry.json", backup_root=d, cfg={}, clip=lambda t: True, count=lambda *a, **k: counted.append((a, k))) == 0
assert counted == [(("script", "script:1_a.py"), {"keep": "secret", "issue": 1})], counted
# an ALARM line that needs him counts too (usage_alarms.py sends its reset ask so)
al = Path(tempfile.mkdtemp())
msg.send("watchdog", "inspector", "ALARM", "NEEDS OWNER: time to reset", runs=al, hc=hc, now=T)
msg.send("watchdog", "inspector", "ALARM", "a lane is stuck", runs=al, hc=hc, now=T)
assert "1 (1 chat)" in C.report(now=T, path=al / "owner_count.json"), C.report(now=T, path=al / "owner_count.json")
# one script ask by three routes counts once: the chat line, its card, then `owner_run.py --cmd` (and without the card)
reg87 = [{"id": "5487", "file": "5487_x.py", "reason": "settings"}]
(d / "r87.json").write_text(json.dumps({"scripts": [{**reg87[0], "kind": "owner-only", "status": "pending"}]}), encoding="utf-8")
for card in (True, False):
    h = Path(tempfile.mkdtemp()) / "c.json"; loud = []
    one = lambda *a, **k: C.note(*a, now=T, path=h, alarm=lambda *x: loud.append(x), **k)
    one("chat", "m5", keep="settings", issue=5487)
    if card:
        kind, key, keep = C.of_step({"key": "k", "check": "script-done:5487_x.py"}, reg87)
        assert one(kind, key, keep=keep, issue=5487) == 1
    with contextlib.redirect_stdout(io.StringIO()):
        assert OR.give("5487", registry=d / "r87.json", backup_root=d, cfg={}, clip=lambda t: True, count=one) == 0
    assert "1 (1 chat)" in C.report(now=T, path=h) and not loud, (card, C.report(now=T, path=h), loud)
# the card's own key is kept: a later route by that key is no new ask, whatever issue it names
h = Path(tempfile.mkdtemp()) / "c.json"
one = lambda kind, key, issue=None, now=T: C.note(kind, key, now=now, path=h, keep="settings", issue=issue, alarm=lambda *x: None)
assert one("chat", "m6", 90) == 1 and one("script", "script:y.py", 90) == 1 and one("script", "script:y.py") == 1 and one("script", "script:y.py", now=T + 86400) == 0
# a card outside the owner-only kinds that merges into an owner-only chat line is a fault, and a raised alarm is repeated with it
h = Path(tempfile.mkdtemp()) / "c.json"; loud = []
one = lambda kind, key, keep, issue=None: C.note(kind, key, now=T, path=h, keep=keep, issue=issue, alarm=lambda *x: loud.append(x))
one("question", "q0", "money"); one("chat", "m7", "secret", 77)
assert len(loud) == 1 and "no fault" in loud[0][1], loud
assert one("question", "q77", "judgment", 77) == 2 and "faults: m7" in C.report(now=T, path=h), C.report(now=T, path=h)
assert len(loud) == 2 and "chat m7" in loud[1][1], loud
assert one("question", "q77", "judgment", 77) == 2 and len(loud) == 2, "once"

# #6356: all supported chat references use the real message sender.
for wording, kind in (("approve PR 5560", "merge-ok"), ("approve PR #5560", "merge-ok"),
                      ("approve card 6165", "step"), ("approve issue 6165", "step"),
                      ("approve PR 6165", "step"), ("approve #6165", "merge-ok"),
                      ("approve card 5560", "merge-ok"),
                      ("run it for PR 5560 (issue #6165)", "step"),
                      ("card 2 of 3, #6165", "step")):
    for chat_first in (True, False):
        runs = Path(tempfile.mkdtemp())
        path = runs / "owner_count.json"
        def send_chat():
            msg.send("executor", "inspector", "ASK", f"NEEDS YOU: {wording}",
                     runs=runs, hc=hc, now=T)
        if chat_first:
            send_chat()
        C.note(kind, "card-id", T, path=path, issue=6165, pr=5560 if kind == "merge-ok" else None,
               keep="settings")
        if not chat_first:
            send_chat()
        rep = C.report(path=path)
        assert "2026-12-23: 1 (" in rep and "faults:" not in rep, (wording, chat_first, rep)
        assert "approve" not in path.read_text(), "the counter stores references and kinds only"

for wording in ("cannot be undone", "can't be undone", "אי אפשר להחזיר"):
    assert C.keep_of_text(wording) == "delete" and C.keep_of_merge(wording) == "delete"
for wording in ("only you can click", "only your account can approve", "לחיצה שרק החשבון שלך יכול לעשות"):
    assert C.keep_of_text(wording) == "account-click" and C.keep_of_merge(wording) == "account-click"
for reason in ("the login test is flaky", "token count is wrong", "misses the limit case",
               "the test deletes the wrong file"):
    assert C.keep_of_merge(reason) == "", reason
assert C.keep_of_merge("rotate the backup keys") == "secret"
assert C.keep_of_merge("requires access to secrets") == "secret"
assert C.keep_of_text("please click or approve") == ""
assert C.keep_of_merge("קובץ של מנגנון המיזוג או תהליכי העבודה") == ""

old = Path(tempfile.mkdtemp()) / "owner_count.json"
old.write_text(json.dumps({"days": {"2026-12-23": {"old": "step"}},
                           "faults": {"2026-12-23": ["old"]},
                           "issues": {"2026-12-23": {"old": 6165}},
                           "aliases": {"2026-12-23": {"m123abc": "old"}},
                           "alarmed": "2026-12-23"}))
assert C.report(path=old) == "2026-12-23: 1 (1 step) faults: old"
assert C.note("chat", "mnew", T, path=old, ref=6165) == 1

# To-do retire pass runs the real close and only removes an unacted ask.
import owner_todo as OT
from unittest.mock import patch
for route in ("withdrawn", "tapped", "chat", "close failed"):
    runs = Path(tempfile.mkdtemp())
    path = runs / "owner_count.json"
    item = {"key": "todo-id", "kind": "step", "check": "local-config",
            "title_he": "choose a colour", "issue": 6165, "why": {"keep": "judgment"}}
    if route == "tapped":
        item["tap_at"] = T * 1000
    C.note("step", item["key"], T, path=path, issue=6165)
    if route == "chat":
        msg.send("executor", "inspector", "ASK", "NEEDS YOU: check card 6165",
                 runs=runs, hc=hc, now=T)
    calls = []
    def close_http(method, url, key, payload):
        calls.append(payload)
        return (503 if route == "close failed" else 200), {}
    with patch.object(C._runner(), "RUNS", runs), patch.object(OT.CM, "http", close_http):
        failed = OT.retire_pass({"url": "https://example.test", "push_key": "test"},
                                [item], {"issue_at": {"todo-id": T}}, T, None)
    assert calls == [{"key": "todo-id", "status": "dropped", "done_by": "retired"}]
    assert failed == (route == "close failed")
    rep = C.report(path=path)
    if route == "withdrawn":
        assert "2026-12-23: 0 withdrawn: 1" == rep, rep
    else:
        assert "2026-12-23: 1 (" in rep and "faults:" in rep and "withdrawn" not in rep, (route, rep)

# #5654: the alarm never falls back to a push to the owner
import alerts
pushed = []
for rule in ("OWNER-ASKS-HIGH",):
    alerts._raise_alarm(rule, "d", "OWNER ASKS: 9 today", now=T, path=Path(tempfile.mkdtemp()) / "a.json", orch_state="dead", health={}, tell=lambda t: 1,
                        inspector=lambda t: 0, push=lambda *a: pushed.append(a), inspector_state="dead", refresh_runs=tempfile.mkdtemp())
assert rule in alerts.NO_PUSH and not pushed, pushed
print("test_owner_count: ok")
