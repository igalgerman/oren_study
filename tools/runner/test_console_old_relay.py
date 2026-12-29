"""#3733 the OLD console site (the game site) redirects the page and answers 410 on every console door, so nothing can be answered there any more: the watchdog asks it for
nothing (no read of answers, no receipt), even while console.json still keeps old_url / old_read_key / old_push_key. The hits on the old routes
are counted in the journal, and a watchdog poll every tick would keep that count from ever going quiet. The own site is read as always and its failure still counts.
Run: python3 tools/runner/test_console_old_relay.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import contextlib, sys, time
sys.argv.append("--dry-run")
import runner as R, console_mirror as CM, owner_q as OQ, qwin as QW, merge_ok as M

REPO, H1 = "o/r", "a" * 40
NEW, OLD = "https://new.test", "https://old.test"
CONF = {"url": NEW, "push_key": "NPK", "read_key": "NRK", "old_url": OLD, "old_read_key": "ORK", "old_push_key": "OPK"}

class Net:
    def __init__(s): s.rows = {NEW: [], OLD: []}; s.down = set(); s.calls = []; s.receipts = []
    def http(s, method, url, key, body=None):
        site = NEW if url.startswith(NEW) else OLD; p = url.split("/api/console/")[1].split("?")[0]; s.calls.append((method, site, p, key))
        if site in s.down: return 503, {}
        if p == "questions": return 200, {"questions": s.rows[site]}
        if p == "merge-receipt": s.receipts.append((site, key, body["state"])); return 200, {"ok": True}
        return 200, {}
net = Net(); CM.http = net.http
answers = []
QW.answer = lambda key, text, via="", repo="", **k: answers.append((key, text, via)) or {}
OQ.mark_answered = lambda key, text="", gh=None: True
OQ.in_repo = lambda repo: contextlib.nullcontext()
pr = {"v": ("OPEN", H1)}; CM.pr_now = lambda repo, n: pr["v"]
row = lambda k, a="כן", via="console": {"repo": REPO, "key": k, "answer": a, "via": via, "answered_at": 1}


assert not hasattr(CM, "old_conf"), "the old-site relay is gone (#3733)"

# an answer on the OLD site is not read any more: nothing is asked of the old site at all
net.rows[OLD] = [row("q1")]; st = {}; opens = {REPO: {"q1"}}
assert CM.pull(opens, CONF, st) is False and answers == [], answers
assert not any(site == OLD for _, site, _, _ in net.calls), "the old site is never asked (it answers 410 and every ask is a counted hit)"
# an answer on the new site still works, once
net.rows = {NEW: [row("q2", "לא")], OLD: [row("q2")]}; st = {}; opens = {REPO: {"q2"}}
CM.pull(opens, CONF, st); CM.pull(opens, CONF, st); assert answers == [("q2", "לא", "console")], answers
assert not any(site == OLD for _, site, _, _ in net.calls)
# the new site unreadable IS a failure (the own site's sync alarm)
net.down = {NEW}; assert CM.pull({REPO: set()}, CONF, {}) is True, "the new site unreadable IS a failure"
net.down = set()

# #5709 an answered row whose `via` is not one the site writes (console, chat-card) is not his answer: not relayed, not marked done, and the card is opened again, once
for bad in ("web", "dot", "", None):
    answers.clear(); net.calls.clear(); net.rows = {NEW: [row("q5", "כן", bad)], OLD: []}; st = {}; opens = {REPO: {"q5"}}
    CM.pull(opens, CONF, st); CM.pull(opens, CONF, st)
    assert answers == [] and REPO + "|q5" not in st["pulled"] and "q5" not in st["pulled"], (bad, answers, st)
    assert sum("question-reopen" in str(c) for c in net.calls) == 1, (bad, net.calls)
answers.clear(); net.rows = {NEW: [row("q6", "כן", "chat-card")], OLD: []}; CM.pull({REPO: {"q6"}}, CONF, {}); assert answers == [("q6", "כן", "chat-card")], answers

# a merge-card tap: the receipt goes to the NEW site only; a receipt entry left from before (marked old) is dropped, never posted to the old site
text = M.question(7, H1, "Tier R rule", "VERDICT: PASS", REPO); st = {}; CM.remember_cards(st, [{"key": "card1", "text": text}], REPO)
answers.clear(); net.receipts.clear(); net.rows = {NEW: [row("card1", M.OK)], OLD: []}
assert CM.pull({REPO: {"card1"}}, CONF, st) is False and answers == [("card1", M.OK, "console")], answers
pr["v"] = ("MERGED", H1); assert CM.receipts(CONF, st) is False
assert net.receipts == [(NEW, "NPK", "merged")], net.receipts
net.receipts.clear(); CM.receipts(CONF, st); assert not net.receipts, "once"
st = {"receipts": {f"{REPO}|old1": {"repo": REPO, "key": "old1", "pr": 7, "head": H1, "prrepo": REPO, "at": time.time(), "old": True}}}
assert CM.receipts(CONF, st) is False and not net.receipts and not st["receipts"], "a receipt owed to the old site is dropped, not sent"

# a card push goes to the `url` of console.json with the push key, never to the old address (was in test_console_copy.py, #5709)
net.calls.clear(); CM.push([{"key": "qk", "text": "שאלה", "gates": [], "at": "2026-12-12T10:00:00Z"}], CONF, {}, "infra", 1_800_000_000, repo=REPO)
assert any(p == "question" or p == "questions" for _, _, p, _ in net.calls) and all(site == NEW and key == "NPK" for _, site, _, key in net.calls), net.calls
print("OK console old site is not asked (#3733)")
