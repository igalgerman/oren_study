"""#6493 a change that is the owner's never merges without his recorded answer on the card of its head: also with no label and no card, and never through his standing chat approval.
The real merge guard, merge_ok and owner_q run here; only the reads of GitHub are fakes. Run: python3 tools/runner/test_6493_owner_gate.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
sys.argv.append("--dry-run")
import fakegh, trust
_login = trust.login      # fixtures: an answer record comes from the App bot, everything else from the owner's login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import runner as R, owner_q as OQ, merge_ok as M, approver as A

H1, REPO = "a" * 40, "o/r"
OQ.CHAT_STATE = Path(TMP) / "qwin_chat.json"; OQ.STANDING_STATE = Path(TMP) / "qwin_standing.json"
CODE = "@@ -1,3 +1,3 @@\n-x = 1\n+x = 2\n"
def row(path, status="modified", previous=""): return {"path": path, "previous": previous, "status": status}

FILES, PR, QCS, ICS, COMMENTS, CARDS = {}, {}, [], [], [], []
def setup(rows, patches=None, labels=(), pr=7):
    """An open PR of issue #5 with these files, a review PASS and green checks, no card and no answer."""
    for box in (QCS, ICS, COMMENTS, CARDS): box.clear()
    FILES["v"] = (rows, patches if patches is not None else {r["path"]: CODE for r in rows or []}, "ok" if rows is not None else "failed")
    PR.clear(); PR.update(number=pr, labels=[{"name": x} for x in labels], body="Fixes #5", title="t", headRefOid=H1, isDraft=False, headRefName="lane/5", comments=COMMENTS, baseRefName="main", state="OPEN",
                          files=[{"path": r["path"]} for r in rows or []])
    for f in (OQ.CHAT_STATE, OQ.STANDING_STATE): f.unlink(missing_ok=True)
def card(head=H1, pr=7):
    text = M.question(pr, head, "t", "PASS", REPO); key = OQ.key_of("#5", text)
    QCS.append({"body": OQ.body(key, "#5", text, gates=(5,)), "author": {"login": "igalgerman"}, "createdAt": "2030-01-01T00:00:00Z"}); return key
def answer(key, text, at="2030-01-01T10:20:00Z"): ICS.append({"body": OQ.answer_body(key, text), "author": {"login": "oren-study-bot"}, "createdAt": at})
def stand(*issues, **kw):
    rec = {"issues": list(issues), "quote": "private words of his", "question": "private question to him", "at": "2030-01-01T09:00:00Z", "until": "2099-01-01T00:00:00Z", **kw}
    OQ.STANDING_STATE.write_text(json.dumps([{k: v for k, v in rec.items() if v is not None}]), encoding="utf-8")
TASK = {}                                         # issue -> (state, state_reason) on GitHub; not named = open; None = the read fails

def fake_gh(*a, **k):
    if reply := fakegh.main_ci_reply(a): return reply
    if a[:2] == ("pr", "view"): return 0, json.dumps({x: PR.get(x) for x in a[a.index("--json") + 1].split(",")})
    if a[:2] == ("pr", "diff"): return 0, "\n".join(f"diff --git a/{f['path']} b/{f['path']}\n{CODE}" for f in PR["files"])
    if a[:2] == ("pr", "comment"): COMMENTS.append({"body": a[a.index("--body") + 1], "author": {"login": "igalgerman"}}); return 0, ""
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": []})
    if a[0] == "api" and (m := re.fullmatch(r"repos/[^/]+/[^/]+/issues/(\d+)", a[1])):
        t = TASK.get(int(m[1]), ("open", None)); return (0, json.dumps({"state": t[0], "state_reason": t[1]})) if t else (1, "HTTP 502")
    return 0, ""
R.gh = fake_gh
R._approver_files_read = lambda pr, log=None: FILES["v"]
R.REVIEW_OK = lambda *a, **k: True                # an Opus PASS on this head: the review is not the question here
R.AUTO_OK = lambda *a, **k: True                  # the worst case: every other way to merge says yes
R.APPROVER_OK = lambda *a, **k: True
R.MERGE_OK_POST = lambda pr, sha, issues, title="", log=None, why=None: CARDS.append((pr, sha, tuple(issues)))
OQ.gate_read = lambda n, **k: (list(ICS), list(QCS))
M.auto_carry_live = lambda *a, **k: None
TIER_R = R.tier_r_files

# ---- 1. one source: every file of his fixed list is refused without his recorded answer, also with no label and when the label list does not know the file; the card is made then ----
HIS = (".claude/hooks/guard.py", ".claude/hooks/tokens_gate.py", ".githooks/pre-push", ".claude/settings.json", ".claude/settings.local.json", ".claude/permissions/x.json",
       "tools/runner/trust.py", "tools/runner/ghauth.py", "tools/runner/script_gate.py", "tools/runner/wording_gate.py", "tools/runner/pc_setting.py", "tools/owner_run.py",
       "tools/runner/owner_apply.py", "tools/runner/owner_apply_allow.json")
CASES = [(p, [row(p)], None) for p in HIS]
CASES += [(f"{p} renamed away", [row("tools/x.py", "renamed", p)], None) for p in HIS]
CASES += [("the owner's login in the config", [row("tools/runner/config.toml")], {"tools/runner/config.toml": '@@ -1 +1 @@\n+owner_login = "x"\n'}),
          ("a real secret in a file named so", [row("tools/runner/login_watch.py")], {"tools/runner/login_watch.py": '@@ -1 +1 @@\n+password = "hunter2hunter2"\n'})]
for knows in (True, False):                       # False = the label list does not know the file (#6439)
    R.tier_r_files = TIER_R if knows else lambda files, patches=None: False
    for name, rows, patches in CASES:
        setup(rows, patches)
        why = R.merge_block(7)
        assert why and "owner" in why and not R.unreadable_gate(why), (name, knows, why)
        assert CARDS == [(7, H1, (5,))], (name, knows, "the card is made at the refusal", CARDS)
        st, _head, _why = R.pr_owner_gate(5, 7)
        assert st == "closed" and len(CARDS) == 1, (name, knows, "the gate query says the same and makes no card", st)
        k = card(); assert R.merge_block(7), (name, "an unanswered card")
        answer(k, M.OK); assert R.merge_block(7) == "" and R.pr_owner_gate(5, 7)[0] == "open", (name, knows, "his yes on this head's card", R.merge_block(7))
        ICS.clear(); answer(k, M.LATER); assert R.merge_block(7), (name, "his 'not now'")
R.tier_r_files = TIER_R
for p in HIS: assert R.tier_r_files([row(p)], {p: CODE}) and R.tier_r_files([{"path": p}]), ("the label list knows it too", p)
# the merge wait uses the same source: no label, a file the label list does not know -> his card, never a merge
R.tier_r_files = lambda files, patches=None: False
setup([row(".githooks/pre-push")])
try: R._merge_ok_wait(7, H1); raise SystemExit("must wait for the owner")
except R.MergeOkWaiting: pass
R.tier_r_files = TIER_R
# the sweep on a GitHub runner refuses too and makes no card (it cannot read the review log)
setup([row(".githooks/pre-push")]); assert R.merge_block(7, no_log=True) and not CARDS
# a failed file read is retried, never a merge and never a card
setup(None); assert R.unreadable_gate(R.merge_block(7)) and not CARDS, R.merge_block(7)
# no more kinds than today: the approver's changes and plain code still merge without him
for p in ("CLAUDE.md", "tools/runner/merge.py", "tools/runner/x.py", "oren2/talents.js"):
    setup([row(p)]); assert R.merge_block(7) == "" and not CARDS, (p, R.merge_block(7))
print("ok 1: one source")

# ---- 2. a standing chat approval that names the task, no card up yet: still closed for his fixed list and for a change of who approves; his answer on the card opens it ----
WHO = ("tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/approver.py", "tools/runner/merge_rules.py", "tools/runner/owner_q.py", "tools/runner/qwin.py", "tools/runner/runner_ownerok.py", "tools/runner/ci_gate.py")
for name, rows, patches in CASES + [(p, [row(p)], None) for p in WHO] + [("an approval setting", [row("tools/runner/config.toml")], {"tools/runner/config.toml": '@@ -1 +1 @@\n+merge_ok_hold = false\n'}),
                                                                         ("a cut file list", None, None), ("an unreadable file list", None, {})]:
    setup(rows, patches); stand(5); want = "error" if name == "an unreadable file list" else "closed"      # a failed read is read again: no card for it, no merge
    if name == "a cut file list": FILES["v"] = (None, {}, "cut")
    assert M.gate_state(7, H1, [5]) == want == M.standing_state(7, H1, [5]), (name, "standing")
    k = card(); assert M.gate_state(7, H1, [5]) == "closed" == M.standing_state(7, H1, [5]), (name, "standing, card up")
    answer(k, M.OK); assert M.gate_state(7, H1, [5]) == "open", (name, "his answer on the card")
# any other change: the standing approval of a named task still counts, and still not for a task he did not name
def state(): a, b = M.gate_state(7, H1, [5]), M.standing_state(7, H1, [5]); assert a == b, (a, b); return a
PLAIN = [row("tools/runner/x.py")]
setup(PLAIN); stand(5); assert state() == "open"
stand(6); assert state() == "closed"
print("ok 2: standing approval")

# ---- 2b. it never replaces the answer to a merge card that was put up (#6424: card up, empty answer, a standing entry that names the task, merged 77 s later) ----
setup([row(".claude/hooks/guard.py")], labels=("owner-merge",)); card(); stand(5, 1, 2, 3, 4); assert state() == "closed" and R.merge_block(7), "the case of #6424"
setup(PLAIN, labels=("owner-merge",)); R.AUTO_OK = R.APPROVER_OK = lambda *a, **k: False
stand(5); assert R.merge_block(7) == "", "no card yet: it counts"
k = card(); assert state() == "closed" and R.merge_block(7), "also a plain change: the unanswered card decides"
answer(k, M.OK); assert M.gate_state(7, H1, [5]) == "open" and R.merge_block(7) == "", "his answer on the card"
ICS.clear(); answer(k, M.LATER); assert state() == "closed" and R.merge_block(7)
setup(PLAIN); card(head="b" * 40); stand(5); assert state() == "closed", "a card of an older head of this PR is unanswered too"
for box in ({"merge_ok": {f"7:{H1}": "posted"}}, {"pending": [{"question": M.question(7, H1, "t", "PASS", REPO)}]}):      # put up, not on GitHub yet
    setup(PLAIN); stand(5); s0 = OQ._state(); OQ._save({**s0, **box}); assert state() == "closed", box; OQ._save(s0); assert state() == "open"
R.AUTO_OK = R.APPROVER_OK = lambda *a, **k: True

# ---- 2c. it expires, stores the question it answered, and ends when its task closes; the entries of before this rule open nothing ----
setup(PLAIN)
stand(5, until="2020-01-01T00:00:00Z"); assert state() == "closed", "expired"
for bad in (None, "", "soon", 5): stand(5, until=bad); assert state() == "closed", ("no readable end date", bad)
for bad in (None, "", "  ", 5): stand(5, question=bad); assert state() == "closed", ("no question", bad)
stand(5, until=None, question=None); before = OQ.STANDING_STATE.read_bytes(); assert state() == "closed" and OQ.STANDING_STATE.read_bytes() == before, "an old entry opens nothing and is not touched"
stand(5)
TASK[5] = ("closed", "completed"); assert state() == "closed", "a later PR tied to a closed task"
TASK[5] = ("open", "reopened"); assert state() == "closed", "it ended when the task closed: a reopened task is not covered"
TASK[5] = None; assert state() == "error", "an unread task: read again, never a merge"
TASK.clear(); assert state() == "open"
# the inspector's command stores the question and the end date, and refuses what would open nothing
import qwin as QW, time
QW.STANDING_STATE = OQ.STANDING_STATE; QW._not_inspector = lambda: ""; QW.log = lambda t: None
setup(PLAIN); assert QW.main(["chat-standing", "5", "--quote", "yes"]) == 2 and not OQ.STANDING_STATE.exists(), "no question, no record"
TASK[5] = ("closed", "completed"); assert QW.main(["chat-standing", "5", "--quote", "yes", "--question", "merge the PR of #5?"]) == 2 and not OQ.STANDING_STATE.exists(), "a closed task"
TASK.clear(); assert QW.main(["chat-standing", "5", "--quote", "yes", "--question", "merge the PR of #5?"]) == 0
e = json.loads(OQ.STANDING_STATE.read_text(encoding="utf-8"))[0]
assert e["question"] == "merge the PR of #5?" and abs(OQ._iso(e["until"]) - time.time() - 7 * 86400) < 60 and state() == "open", e
TASK[5] = ("closed", "completed"); assert QW.main(["chat-standing", "5", "--quote", "stop", "--revoke"]) == 0; TASK.clear(); assert state() == "closed", "a revoke needs no question and no open task"
print("ok 2b, 2c: a card decides alone; expiry, question, end of the task")

# ---- 3. a merge his answer opened writes ONE line on the PR: which record and when, no private words ----
def lines(): return [c["body"] for c in COMMENTS if "OWNER-GATE" in c["body"]]
setup([row(".claude/hooks/guard.py")]); k = card(); answer(k, M.OK)
PR["commits"] = [{"committedDate": "2030-01-01T01:00:00Z"}]
COMMENTS.append({"body": "VERDICT: PASS\nTEST: T0", "createdAt": "2030-01-01T02:00:00Z", "author": {"login": "igalgerman"}})
R.merge_block, _real_block = (lambda pr, *a, **kw: _real_block(pr, *a, **kw)), R.merge_block
rc, out = R.sys.modules["merge"].merge_pr("7"); assert rc == 0, out
assert len(lines()) == 1 and k in lines()[0] and H1[:7] in lines()[0] and "2030-01-01 12:20" in lines()[0] and M.OK not in lines()[0], lines()
R.OWNER_GATE_NOTE(7, H1, [5]); assert len(lines()) == 1, "never twice"
# through a standing approval (a change where it still counts): the line says so and quotes nothing
setup(PLAIN, labels=("owner-merge",)); stand(5); TASK[5] = ("closed", "completed"); R.OWNER_GATE_NOTE(7, H1, [5]); TASK.clear()      # this very merge closed the task
assert len(lines()) == 1 and "standing" in lines()[0] and "2030-01-01 11:00" in lines()[0] and "private words" not in lines()[0], lines()
# no answer of his opened it: no line; nor for a merge that did not need one, though a standing approval names its task
setup(PLAIN); stand(5); R.OWNER_GATE_NOTE(7, H1, [5]); assert not lines()
setup([row("tools/runner/x.py")]); R.OWNER_GATE_NOTE(7, H1, [5]); card(); R.OWNER_GATE_NOTE(7, H1, [5]); assert not lines()
# both merge paths call it: the hand merge (above) and the runner's own CI merge
import inspect
assert "OWNER_GATE_NOTE(" in inspect.getsource(R._ci_integrate).split('if res[0] == "merged":')[1].split("return 0")[0]
print("ok 3: the record line")

# ---- 4. the daily check: merged PRs against the rule; #6439 (the command guard, no card, no answer) is the case ----
import owner_merge_audit as OA, watchdog as W
from datetime import datetime, timezone
NOW = 1900000000.0
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
MERGED, FILES_OF, alarms, asked = [], {}, [], []
def merged(n, path, ago_h=2, at=True): MERGED.append({"number": n, "merged_at": iso(NOW - ago_h * 3600) if at else None, "updated_at": iso(NOW - ago_h * 3600), "head": {"sha": f"{n:040x}"}, "body": "Fixes #5"}); FILES_OF[n] = ([row(path)], {path: CODE}, "ok")
LIST_RC = [0]
def audit_gh(*a, **k):
    if a[0] == "api" and "pulls?" in a[1]:
        asked.append(a[1]); page = int(re.search(r"[?&]page=(\d+)", a[1])[1]); return LIST_RC[0], json.dumps(MERGED if page == 1 else [])
    return fake_gh(*a, **k)
R.gh = audit_gh; R._approver_files_read = lambda pr, log=None: FILES_OF[int(pr)]
def tick(now=NOW): OA.tick(now, lambda rule, subject, text: alarms.append((rule, subject, text)), lambda t: None)
setup([])
merged(6439, ".claude/hooks/guard.py"); merged(6440, "tools/runner/merge.py"); merged(6441, ".githooks/pre-push"); merged(6442, ".claude/settings.json", at=False); merged(6300, ".claude/settings.json", ago_h=60)
answer(card(f"{6441:040x}", pr=6441), M.OK)
LIST_RC[0] = 1; tick(); assert not alarms and len(asked) == 1, "an unread list is read again"
LIST_RC[0] = 0; tick()
assert [a[1] for a in alarms] == ["pr-6439"] and "6439" in alarms[0][2] and "orchestrator" in alarms[0][2], alarms      # not: the approver's file, the answered one, the closed one, the one of an earlier day
assert len(lines()) == 1 and "#6441" in lines()[0], ("a missing record line is written now", lines())
seen = len(asked); tick(); tick(NOW + 600); assert len(asked) == seen and len(alarms) == 1, "once a day, one alarm per PR"
tick(NOW + 86400); assert len(asked) > seen and len(alarms) == 1, "the next day reads again, a PR already told is not told again"
# more merges than one pass takes, and a failed file read: nothing is dropped
MERGED.clear(); alarms.clear()
D = NOW + 2 * 86400
for n in range(7001, 7001 + OA.PER_TICK + 2): merged(n, ".claude/settings.json", ago_h=-47)
FILES_OF[7001] = (None, {}, "failed")
tick(D); tick(D + 120); assert len(alarms) == OA.PER_TICK + 1 and "pr-7001" not in [a[1] for a in alarms], alarms
FILES_OF[7001] = FILES_OF[7002]; tick(D + 240); assert len(alarms) == OA.PER_TICK + 2, "read at a later pass"
assert "owner_merge_audit.tick(" in inspect.getsource(W.nightly_tick), "the watchdog runs it"
print("ok 4: the daily check")

print("ok test_6493_owner_gate")
