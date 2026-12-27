# #4242: one failed read of the PR's file list never sends the owner a card that says "the file list cannot be read".
# A failed read is retried, posts nothing (the next pass tries again) and keeps failing -> ONE alarm per head; a list GitHub really cuts
# (> 3000 files) still goes to the owner; a card posted because the run cap refused the approver says that. Run: python3 tools/runner/test_card_read.py
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import json, sys
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, mergegap as MG, approver

H, REPO = "c" * 40, "o/r"
NO_LIST = "לא ניתן לקרוא את רשימת הקבצים"          # owner_areas.plain_he of "no readable file list"
AREA = "כלי העבודה של המערכת"                       # a plain tools/runner/ area

# ---- R._approver_files_read: a really cut list is told apart from a failed read ----
def fake_run(pages, total, fail_first=0, log_calls=None):
    """gh api repos/R/pulls/N -> {changed_files}; .../files?...&page=P -> the rows of page P. The first `fail_first` calls fail."""
    n = [0]
    def run(cmd, log=None, **k):
        n[0] += 1
        if log_calls is not None: log_calls.append(cmd[-1])
        if n[0] <= fail_first: return 1, ""
        if "page=" in cmd[-1]:
            p = int(cmd[-1].rsplit("page=", 1)[1])
            return 0, json.dumps(pages[p - 1] if p <= len(pages) else [])
        return 0, json.dumps({"changed_files": total})
    return run
rows = lambda n, start=0: [{"filename": f"tools/runner/f{i}.py", "status": "modified", "patch": "x"} for i in range(start, start + n)]
_run = R.run
try:
    R.run = fake_run([rows(3)], 3)
    files, pt, st = R._approver_files_read(7)
    assert st == "ok" and [f["path"] for f in files] == [f"tools/runner/f{i}.py" for i in range(3)], (files, st)
    calls = []; R.run = fake_run([rows(3)], 3, fail_first=1, log_calls=calls)
    assert R._approver_files_read(7)[2] == "failed" and len(calls) == 1, calls
    R.run = fake_run([rows(3)], 3, fail_first=99)                                 # keeps failing
    assert R._approver_files_read(7)[::2] == (None, "failed")
    R.run = fake_run([rows(2)], 3)                                                # count differs from changed_files (a page missing): failed, not cut
    assert R._approver_files_read(7)[2] == "failed"
    R.run = fake_run([rows(100, 100 * i) for i in range(30)], 3500)               # GitHub lists 3000 of 3500 files: really cut
    files, pt, st = R._approver_files_read(7)
    assert files is None and st == "cut", st
    R.run = fake_run([rows(3)], 3)
    assert R._approver_files(7)[0] is not None                                    # the old two-value call still works
finally: R.run = _run
print("ok #4242 file-list read: ok, failed, cut")

# ---- the default card path of ensure_item (no post= / why= given, as mergegap._default_card calls it) ----
posted, alarms = [], []
OQ.post = lambda w, text, gates=(), **kw: posted.append(text) or "url"
M._alarm = lambda pr, head, text: alarms.append((pr, head, text)) or "told"
M.FINAL = lambda pr, head: ""          # #4864: the PR is final here (its own test: test_4864_card_final.py)
reads = []
def reader(seq):
    def f(pr, log=None):
        reads.append(pr); s = seq[min(len(reads) - 1, len(seq) - 1)]
        return ([{"path": "tools/runner/credit_cap.py"}], {}, "ok") if s == "ok" else (None, {}, s)
    return f
lab = lambda *a, **k: (0, json.dumps({"labels": []}))
_gh = R.gh; R.gh = lab
def ask(pr=7, head=H):
    return M.ensure_item(pr, [5], head, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", head), existing=[], rejected=lambda: False)
try:
    R._approver_files_read = reader(["failed", "ok"])
    assert ask() is None and posted == [] and alarms == [], (posted, alarms)       # pass 1: the read failed: no card, no alarm yet, retried next pass
    assert ask() == "url" and len(posted) == 1, posted                             # pass 2: one card
    assert NO_LIST not in posted[0] and AREA in posted[0], posted[0]               # with the real area, never 'cannot be read'
    assert alarms == []
    assert ask() in ("url", "") and len(posted) == 1                               # asked again: still one card

    posted.clear(); reads.clear()
    R._approver_files_read = reader(["failed"])                                    # keeps failing on every pass for another head
    H2 = "d" * 40
    for i in range(M.READ_FAIL_ALARM + 2): assert ask(8, H2) is None
    assert posted == [] and len(alarms) == 1, (posted, alarms)                     # ONE alarm for that head, never a card
    assert alarms[0][:2] == (8, H2) and "#8" in alarms[0][2] and H2[:7] in alarms[0][2], alarms

    posted.clear(); reads.clear(); alarms.clear()
    R._approver_files_read = reader(["cut"])                                       # GitHub itself cut the list: the owner decides
    H3 = "e" * 40
    assert ask(9, H3) == "url" and len(posted) == 1 and NO_LIST in posted[0] and alarms == [], (posted, alarms)
finally: R.gh = _gh
print("ok #4242 ensure_item: failed read posts nothing, then one card, or one alarm")

# A changed head can need a card after an earlier no even with no owner-only area.
from unittest.mock import patch as mock
after_head = "9" * 40
with (mock.object(M, "card_info", return_value=("ok", "", "plain")),
      mock.object(M, "changed_after_no", return_value=True),
      mock.object(M, "auto_carry_live", return_value=False)):
    assert ask(17, after_head) == "url"
assert M.WHY_AFTER_NO in posted[-1]
posted.clear()

# ---- a run-cap refusal stays with the orchestrator ----
now = 2_000_000_000.0
row = {"pr": 7, "n": 5, "sha": H, "held": "tier-r", "untested": False, "since": now - 600, "body": "Fixes #5", "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False}
def step(stuck):
    cards, st = [], {}
    MG.tier_r_step([dict(row)], st, lambda k: (0, ""), lambda *a: None, now, card=lambda r: cards.append(r) or "", gate=lambda r: "closed",
                   rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "", first=lambda r: "slack-notify", stuck=lambda r: stuck, approved=lambda r: False)
    return cards
c = step("refused")
assert c == [], c
cap = []; _ei = M.ensure_item
M.ensure_item = lambda *a, **k: cap.append(k.get("why")) or "url"
_rec, _iss = M.recorded, R.pr_issues
M.recorded = lambda pr, sha: False
try:
    MG._default_card({**row, "why": M.WHY_AFTER_NO})
    MG._default_card(dict(row))
finally: M.ensure_item, M.recorded = _ei, _rec
assert cap == [M.WHY_AFTER_NO, None], cap                              # the default card passes the reason on (none = the area)
print("ok #5806 a run-cap refusal posts no card")

# ---- #4242 fix round: the alarm counts as told only when it reached someone; a read that works clears the count; an unreadable approver-first kind waits ----
import alerts
M2 = M; out = [None]; sent = []
M2._alarm = lambda pr, head, text: sent.append(head) or out[0]                         # the watchdog alarm: None = lock busy, 'dropped' ...
R._approver_files_read = reader(["failed"]); reads.clear()
R.gh = lab
try:
    HA = "1" * 40
    for i in range(M.READ_FAIL_ALARM + 1): assert ask(11, HA) is None
    assert len(sent) == 2, sent                                                           # the 3rd try alarmed (busy), the 4th tries again: not told until it really went out
    out[0] = "told"; assert ask(11, HA) is None and len(sent) == 3
    assert ask(11, HA) is None and len(sent) == 3                                         # went out once: never again for this head
    HB2 = "2" * 40; out[0] = "told"
    ask(12, HB2); ask(12, HB2)
    R._approver_files_read = reader(["ok"]); posted.clear(); assert ask(12, HB2) == "url"       # a read that works clears the count
    assert not (OQ._state().get("merge_ok_read_fail") or {}).get(f"12:{HB2}")
finally: R.gh = _gh
cards, al = [], []
st = {}
for _ in range(M.READ_FAIL_ALARM):
    MG.tier_r_step([dict(row)], st, lambda k: (0, ""), lambda *a: al.append(a), now, card=lambda r: cards.append(r) or "", gate=lambda r: "closed",
                   rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "", first=lambda r: None, stuck=lambda r: "", approved=lambda r: False)
assert cards == [], cards                                                                  # the kind could not be read: no owner card from a second read, next pass again
print("ok #4242 fix round: alarm told only when sent, count cleared, unreadable kind waits")

# ---- #4382: a head that already has a recorded card never counts a failed file-list read, and a pass with no gh budget left is no failed read ----
HK = "7" * 40
s0 = OQ._state(); s0.setdefault("merge_ok", {})[f"21:{HK}"] = "posted"; s0.pop("merge_ok_read_fail", None); OQ._save(s0)
sent2 = []; M._alarm = lambda pr, head, text: sent2.append(head) or "told"
R._approver_files_read = reader(["failed"]); reads.clear()
for _ in range(M.READ_FAIL_ALARM + 2):
    r = M.ensure_item(21, [5], HK, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", HK), existing=[], rejected=lambda: False)
    assert r == "posted", r                                                        # the recorded card comes back
assert reads == [] and sent2 == [], (reads, sent2)                                 # no file-list read, no alarm
row21 = {**row, "pr": 21, "sha": HK}
st, al = {}, []
for _ in range(M.READ_FAIL_ALARM + 1):
    MG.tier_r_step([dict(row21)], st, lambda k: (0, ""), lambda *a: al.append(a), now, card=lambda r: None, gate=lambda r: "closed",
                   rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "", first=lambda r: None, stuck=lambda r: "", approved=lambda r: False)
assert sent2 == [] and not (OQ._state().get("merge_ok_read_fail") or {}).get(f"21:{HK}"), "a recorded card: the unreadable kind counts no failed try"
# no card, no gh budget left: not counted; with budget left: counted (alarm after 3)
HN = "8" * 40; _ql = R.ghcache.quick_left
R.ghcache.quick_left = lambda: 0.0
for _ in range(M.READ_FAIL_ALARM + 1): MG.merge_ok_read_failed({"pr": 22, "sha": HN})
assert sent2 == [], sent2
R.ghcache.quick_left = lambda: 30.0
try:
    for _ in range(M.READ_FAIL_ALARM): MG.merge_ok_read_failed({"pr": 22, "sha": HN})
finally: R.ghcache.quick_left = _ql
assert sent2 == [HN], sent2                                                        # a real failed read with budget left still alarms once after 3 tries
print("ok #4382 recorded card: no read, no alarm; no budget: not a failed read")
# ---- #4609: a spent gh quick budget is no failed try (no count, no alarm); an answered head reads nothing ----
sent2 = []; M._alarm = lambda pr, head, text: sent2.append(head) or "told"
H9 = "9" * 40
q = R.ghcache.quick(0); q.__enter__()                                                        # the budget is gone
try:
    for _ in range(M.READ_FAIL_ALARM + 2): MG.merge_ok_read_failed({"pr": 90, "sha": H9})
finally: q.__exit__(None, None, None)
assert sent2 == [] and not (OQ._state().get("merge_ok_read_fail") or {}).get(f"90:{H9}"), (sent2, OQ._state().get("merge_ok_read_fail"))
for _ in range(M.READ_FAIL_ALARM): MG.merge_ok_read_failed({"pr": 90, "sha": H9})            # a real failure with budget left still counts and alarms once
assert sent2 == [H9], sent2
reads9 = []
for g, d in (("open", False), ("closed", True)):                                             # answered yes / not now for this head: no file-list read
    MG.tier_r_step([dict(row)], {}, lambda k: (0, ""), lambda *a: None, now, card=lambda r: "", gate=lambda r, g=g: g, declined=lambda r, d=d: d,
                   rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "", first=lambda r: reads9.append(1), stuck=lambda r: "", approved=lambda r: False)
assert reads9 == [], reads9
print("ok #4609 spent budget is no failed try; answered head reads no list")

# ---- #4386: the card of a PR whose base is not main names only the PR's own areas, and says it merges into another branch ----
_rd, _gh2, _run2 = R._approver_files_read, R.gh, R.run
try:
    R._approver_files_read = lambda pr, log=None: ([{"path": p} for p in ("FLOW.md", "oren2/talents.js", "tools/runner/x.py")], {}, "ok")   # vs the base: main's files came in with a merge of main
    R.gh = lambda *a, **k: (0, json.dumps({"labels": [], "baseRefName": "lane/3954", "headRefOid": "9" * 40}))
    R.run = lambda cmd, log=None, **k: (0, "oren2/talents.js\n")                      # compare main...head: only the PR's own file differs from main
    st, why, plain = M.card_info(31)
    assert st == "ok" and plain.startswith(M.STACKED_NOTE) and "המשחק" in plain and "הכללים" not in plain and "כלי" not in plain, plain
    R.gh = lambda *a, **k: (0, json.dumps({"labels": [], "baseRefName": "main", "headRefOid": "9" * 40}))
    st, why, plain = M.card_info(32)
    assert M.STACKED_NOTE not in plain and "הכללים" in plain, plain                   # a PR on main: unchanged card
    R.gh = lambda *a, **k: (0, json.dumps({"labels": [], "baseRefName": "lane/3954", "headRefOid": "9" * 40}))
    R.run = lambda cmd, log=None, **k: (1, "")
    assert M.card_info(33)[0] == "failed"                                              # compare unreadable: no card from a guess
finally: R._approver_files_read, R.gh, R.run = _rd, _gh2, _run2
print("ok #4386 stacked PR card: own areas only, says it merges into another branch")
