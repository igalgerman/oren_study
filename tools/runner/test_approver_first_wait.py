"""#3049 (fix round): a PR of the three moved kinds waits for the Opus approver and gets NO owner card, in _merge_ok_wait AND the merge_ok_sweep;
the card comes only when the approver rejected, never started or never answered. Run: python3 tools/runner/test_approver_first_wait.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, merge_ok as M
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py

H1 = "a" * 40
PR = {"labels": [{"name": "owner-merge"}], "body": "Fixes #5", "title": "slack fix", "headRefOid": H1, "isDraft": False, "files": [], "headRefName": "lane/5",
      "comments": [{"body": "VERDICT: PASS", "author": {"login": "igalgerman"}, "createdAt": "2030-01-01T00:00:00Z"}]}
def fake_gh(*a, **k):
    if a[:2] == ("pr", "view"): return 0, json.dumps({k_: PR.get(k_) for k_ in a[a.index("--json") + 1].split(",")})
    if a[:2] == ("pr", "checks"): return 0, json.dumps([{"name": "tests", "bucket": "pass"}])
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": []})
    return 0, ""
R.gh = fake_gh
R.MERGE_OK = lambda pr, head, issues: "closed"
R.REVIEW_OK = lambda *a, **k: True
R.AUTO_OK = lambda *a, **k: False             # the no-card rule refuses these kinds (merge_rules.approver_first_refusal)
R.APPROVER_OK = lambda *a, **k: False
asked, posted = [], []
ask_writes = [True]          # a real _approver_ask writes the one-time code of the run it started (no code: refused / file read failed)
def fake_ask(pr, sha, issues, d, log=None):
    asked.append(pr)
    if ask_writes[0]:
        m = R._approver_mark(pr, sha, issues); m.parent.mkdir(parents=True, exist_ok=True); m.write_text("0123456789abcdef", encoding="utf-8")
    return ask_writes[0]
R.APPROVER_ASK = fake_ask
M.ensure_item = lambda *a, **k: posted.append(a) or "url"
R.MERGE_OK_POST = lambda pr, sha, issues, title, log=None, why="": posted.append((pr, why)) or "url"
stuck = [""]
R.APPROVER_STUCK = lambda pr, sha, issues: stuck[0]

# a moved kind: the approver is asked, the wait is a model wait (no owner card)
R.APPROVER_FIRST = lambda pr, labels, log=None: "slack-notify"
try: R.merge_ok_wait(7, H1); raise SystemExit("must wait")
except R.MergeOkWaiting as e: assert e.model and not e.unreadable and "approver" in str(e) and "slack-notify" in str(e), e
assert asked == [7] and posted == [], (asked, posted)
# the approver rejected / never started / never answered: ONE owner card with that reason
for why in ("rejected", "no answer"):
    posted.clear(); stuck[0] = why
    try: R.merge_ok_wait(7, H1); raise SystemExit("must wait")
    except R.MergeOkWaiting as e: assert not e.model, e
    assert posted == [(7, R.APPROVER_WHY_HE[why])], (why, posted)
# #3615: 'not started' is never a card: the approver is started again and the PR waits for it
posted.clear(); stuck[0] = "not started"
try: R.merge_ok_wait(7, H1); raise SystemExit("must wait")
except R.MergeOkWaiting as e: assert e.model, e
assert posted == [], posted
# an ordinary Tier R PR (no moved kind): the owner card at once, as before
posted.clear(); stuck[0] = ""; R.APPROVER_FIRST = lambda pr, labels, log=None: ""
R._approver_mark(7, H1, [5]).unlink(missing_ok=True); ask_writes[0] = False   # #2991: with an approver run of ours live for the head, main waits for it (no card yet); here none runs
try: R.merge_ok_wait(7, H1); raise SystemExit("must wait")
except R.MergeOkWaiting as e: assert not e.model
assert posted == [(7, "")], posted
ask_writes[0] = True

# the sweep: no card for a moved kind while the approver works; a card once it is stuck; ordinary PRs unchanged
def sweep_pr(head):
    return {"number": 1690, "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": head, "body": "Fixes #5",
            "statusCheckRollup": [{"conclusion": "SUCCESS"}], "files": [{"path": "tools/runner/slack_io.py"}], "commits": [{"committedDate": "2030-01-01T00:00:00Z"}],
            "comments": [{"body": f"review head {head[:7]}\nTEST: T0\nVERDICT: PASS", "createdAt": "2030-01-02T00:00:00Z", "author": {"login": "igalgerman"}}]}
cards = []
post = lambda pr, sha, issues, title, verdict: cards.append(pr) or "url"
nolab = lambda n: []
assert R.merge_ok_sweep([sweep_pr(H1)], post=post, issue_labels=nolab, first=lambda pr, labels: "slack-notify") == [] and cards == []
stuck[0] = "rejected"
assert R.merge_ok_sweep([sweep_pr(H1)], post=post, issue_labels=nolab, first=lambda pr, labels: "slack-notify") == [1690] and cards == [1690]
stuck[0] = ""; cards.clear()
assert R.merge_ok_sweep([sweep_pr(H1)], post=post, issue_labels=nolab, first=lambda pr, labels: "") == [1690] and cards == [1690]
print("ok #3049 approver-first wait: no owner card while the approver works")

# ---- fix round 4: no approver code for the head is never a silent wait (a card, or the approver is started there) ----
H2, H3, H4, H5 = "b" * 40, "c" * 40, "d" * 40, "e" * 40
R.APPROVER_FIRST = lambda pr, labels, log=None: "slack-notify"; stuck[0] = ""
# (c) the first file read in _approver_ask failed: no marker, yet APPROVER_FIRST names a kind -> no card (#3615), the approver is asked again
asked.clear(); posted.clear(); ask_writes[0] = False
try: R.merge_ok_wait(7, H2); raise SystemExit("must wait")
except R.MergeOkWaiting as e: assert e.model and e.kind, e          # #3615: no card for a head the approver never ran on; started again next pass
assert asked == [7] and posted == [], (asked, posted)
# (a) a head that moved after the lane ended (main merged in): the sweep starts the approver for it and posts no card while it works
cards.clear(); asked.clear(); ask_writes[0] = True
assert R.merge_ok_sweep([sweep_pr(H3)], post=post, issue_labels=nolab, first=lambda pr, labels: "slack-notify") == [] and cards == [] and asked == [1690], (cards, asked)
assert R.merge_ok_sweep([sweep_pr(H3)], post=post, issue_labels=nolab, first=lambda pr, labels: "slack-notify") == [] and asked == [1690], asked     # once per head
# (b) a cloud / manual PR whose approver cannot be started here (no code): the owner card, never a silent wait
cards.clear(); asked.clear(); ask_writes[0] = False
assert R.merge_ok_sweep([sweep_pr(H4)], post=post, issue_labels=nolab, first=lambda pr, labels: "slack-notify") == [] and cards == [] and asked == [1690], (cards, asked)   # #3615: never a card
ask_writes[0] = True
assert R.approver_first_stuck(1690, H5, [5]) == "not started"          # no d: never asks, no code = stuck
print("ok #3049 fix round 4: no approver code for the head -> the approver is started, never a card")

# ---- #3615: head moved after an old-head REJECT -> approver started for the new head, no card; PASS on the new head -> merge path; stacked PR -> no card ----
H6, H7 = "6" * 40, "7" * 40
real_stuck = R.APPROVER_STUCK
R.APPROVER_STUCK = lambda pr, sha, issues: "rejected" if sha == H6 else real_stuck(pr, sha, issues)    # old head REJECT; the new head has no approver row
cards.clear(); asked.clear(); ask_writes[0] = True
first = lambda pr, labels: "slack-notify"
assert R.merge_ok_sweep([sweep_pr(H7)], post=post, issue_labels=nolab, first=first) == [] and cards == [] and asked == [1690], (cards, asked)
assert R.approver_first_stuck(1690, H7, [5]) == "" and not R.approver_first_stuck(1690, H7, [5]) in R.CARD_STUCK   # started, working
R.APPROVER_STUCK = real_stuck
# a stuck 'not started' marker (start never ran) is cleared so it is asked again, never carded
R.APPROVER_STUCK = lambda pr, sha, issues: "not started"
mk = R._approver_mark(1690, H7, [5]); mk.parent.mkdir(parents=True, exist_ok=True); mk.write_text("0123456789abcdef", encoding="utf-8")
assert R.approver_first_stuck(1690, H7, [5]) == "not started" and mk.exists()      # a status read (no d) has no side effect
assert R.approver_first_stuck(1690, H7, [5], {"labels": [], "title": ""}) == "not started" and not mk.exists()   # the asking caller clears it
R.APPROVER_STUCK = real_stuck
# the approver PASSED this head: the sweep's no-approver-card rule no longer holds it (stuck == '' with APPROVER_OK is the merge path; a card only for rejected / silent)
assert "not started" not in R.CARD_STUCK and set(R.CARD_STUCK) == {"rejected", "no answer", "refused", "approved after his no"}      # #5685: the last one
# a PR stacked on another open PR gets no card
cards.clear(); sp = sweep_pr(H1); sp["baseRefName"] = "lane/9"
assert R.merge_ok_sweep([sp], post=post, issue_labels=nolab, first=lambda pr, labels: "") == [] and cards == []
PR["baseRefName"] = "lane/9"
try: R.merge_ok_wait(7, H1); raise SystemExit("must wait")
except R.MergeOkWaiting as e: assert "stacked" in str(e), e
PR.pop("baseRefName")
print("ok #3615 no card on a head the approver never decided; stacked PR no card")

# the notice reads labels, and computes the kind BEFORE it writes its marker (a failed read must not lose the notice)
import approver as A, owner_push
sent, seen = [], []
body = "Fixes #5"
C = [{"body": "שינוי קטן.\napprover PR #7 head " + H1 + " APPROVE " + "0123456789abcdef", "author": {"login": "igalgerman"}}]
R.trust.only = lambda cs: list(cs); R.MERGE_OK = lambda pr, sha, issues: "closed"
R.gh = lambda *a, **k: (seen.append(a) or (0, json.dumps({"body": body, "comments": C, "labels": [{"name": "owner-merge"}]})))
mark = R._approver_mark(7, H1, [5]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text("0123456789abcdef", encoding="utf-8")
owner_push.send = lambda t, silent=False: sent.append(t) or True
R._approver_files = lambda pr, log=None: (_ for _ in ()).throw(RuntimeError("read failed"))
assert R._approver_notice(7, H1) is False and sent == [] and not mark.with_name(f"approver_notice_{H1[:12]}").exists()   # failed read: nothing lost, retried next pass
R._approver_files = lambda pr, log=None: ([{"path": "tools/runner/slack_io.py", "status": "modified"}], {"tools/runner/slack_io.py": "@@ -1 +1 @@\n-    text = text[:3000]\n+    text = text[:3500]\n"})
assert R._approver_notice(7, H1) is True and len(sent) == 1 and A.KIND_HE["slack-notify"] in sent[0] and "לבטל" in sent[0], sent
assert any("labels" in a[a.index("--json") + 1] for a in seen if "--json" in a), seen
print("ok #3049 approver notice")

# ---- held_merge_ok: a moved kind's hold is NOT released by an Opus review alone (it would restart the issue every pass); only the approval or a stuck approver releases it ----
class E: unreadable = False; pr = 7; sha = H1; issues = [5]; model = True; kind = "slack-notify"
R.CFG["merge_ok_hold"] = True
assert R.merge_ok_hold(5, E) is True
info = {"pr": 7, "sha": H1}
approved = [False]; stuck[0] = ""
R.REVIEW_OK = lambda *a, **k: True                       # an Opus medium+ review PASS on the head
R._approved_for = lambda pr, sha, issues: approved[0]
assert R.held_merge_ok(5, info) is True, "the review alone must not release a moved kind"
assert R._resume_file(5, "merge_ok_hold").exists()
approved[0] = True; assert R.held_merge_ok(5, info) is False and not R._resume_file(5, "merge_ok_hold").exists()          # approved: released
approved[0] = False; assert R.merge_ok_hold(5, E) and R.held_merge_ok(5, info) is True
stuck[0] = "no answer"; assert R.held_merge_ok(5, info) is False and not R._resume_file(5, "merge_ok_hold").exists()      # stuck: released (the merge step posts the card)
stuck[0] = ""
# (c) a moved-kind hold for a head with no approver code (failed first file read) is released at once: the merge step asks again or posts the card
class E3(E): sha = "f" * 40
assert R.merge_ok_hold(5, E3) and R.held_merge_ok(5, {"pr": 7, "sha": "f" * 40}) is False and not R._resume_file(5, "merge_ok_hold").exists()
class E2(E): kind = ""
assert R.merge_ok_hold(5, E2) and R.held_merge_ok(5, info) is False, "a plain model hold keeps the #2644 release on an Opus review"
print("ok #3049 held_merge_ok: moved-kind hold released only by approval or a stuck approver")

# ---- #4004: a start refused by the run cap leaves no 'working approver' marker; the PR ends with a run or an owner card that says why; ONE alarm ----
import remote, review_log
H8 = "8" * 40
R.APPROVER_ASK = R._approver_ask; R.APPROVER_STUCK = R._approver_stuck
R._approver_files = lambda pr, log=None: ([{"path": "tools/runner/slack_io.py", "status": "modified"}], {})
starts_res = [{"ok": False, "error": "LIMIT: #5: 4 model starts (limit 4)", "limit": True}]
remote.start = lambda *a, **k: starts_res[0]
D = {"labels": [], "title": "t"}
assert R._approver_ask(1690, H8, [5], D) is False
assert R._approver_code(1690, H8, [5]) == "", "a refused start must leave no marker that counts as a working approver"
assert R.approver_first_stuck(1690, H8, [5]) in R.CARD_STUCK, "refused by the cap: an owner card, never a silent wait"
assert R.approver_first_stuck(1690, H8, [5], D) == "refused", "asking again does not start (or log) a second time for the head"
assert "refused" in R.APPROVER_WHY_HE and R.approver_why(1690, H8, [5], "refused")
# the sweep posts the card that says why
cards.clear()
assert R.merge_ok_sweep([sweep_pr(H8)], post=post, issue_labels=nolab, first=lambda pr, labels: "slack-notify") == [1690] and cards == [1690], cards
# a failed start that is NOT the cap (hc error): no marker either, retried next pass, never a card
H9 = "9" * 40
starts_res[0] = {"ok": False, "error": "hc run exit 1"}
assert R._approver_ask(1690, H9, [5], D) is False and R._approver_code(1690, H9, [5]) == ""
assert R.approver_first_stuck(1690, H9, [5]) == "not started"
# mergegap: ONE alarm per head for a refused approver, none repeated while nothing changes
import mergegap as G
rows = [{"pr": 1690, "n": 5, "sha": H8, "p0": False, "held": "tier-r", "untested": False, "since": 0, "body": "Fixes #5", "title": "t", "labels": []}]
alarms, st = [], {}
for _ in range(3):
    G.tier_r_step(rows, st, lambda k: (1, "x"), lambda *a: alarms.append(a), 10**9, card=lambda r: None, gate=lambda r: "closed", first=lambda r: "slack-notify",
                  stuck=lambda r: "refused", rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: None)
assert len([a for a in alarms if "refused" in a[2] or "cap" in a[2]]) == 1, alarms
print("ok #4004 refused approver start: no marker, owner card with the reason, one alarm")
