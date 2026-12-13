"""#3730 after the switch to the console's own site the owner's phone page / connector may still be on the OLD site: an answer given there is still relayed
(read-only pull of old_url), once; the old site never trips the sync alarm; a merge-card tap there gets its receipt there. No old_* in console.json = nothing asked of any old site.
Run: python3 tools/runner/test_console_old_relay.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import contextlib, sys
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

assert CM.old_conf(CONF) == {"url": OLD, "read_key": "ORK", "push_key": "OPK", "old": True}
assert CM.old_conf({"url": NEW, "push_key": "p", "read_key": "r"}) is None and CM.old_conf({**CONF, "old_url": NEW}) is None and CM.old_conf({**CONF, "old_read_key": ""}) is None

# an answer given on the OLD site after the switch is still relayed, once
net.rows[OLD] = [row("q1")]; st = {}; opens = {REPO: {"q1"}}
assert CM.pull(opens, CONF, st) is False and answers == [("q1", "כן", "console")], answers
assert all(k == "ORK" for m, site, p, k in net.calls if site == OLD) and all(m == "GET" for m, site, p, k in net.calls if site == OLD), "the old site is only READ, with its read key"
CM.pull(opens, CONF, st); assert len(answers) == 1, "never twice"
# an answer on the new site still works; and the same key answered on both sites is relayed once
answers.clear(); net.rows = {NEW: [row("q2", "לא")], OLD: [row("q2")]}; st = {}; opens = {REPO: {"q2"}}
CM.pull(opens, CONF, st); assert answers == [("q2", "לא", "console")], answers
# the old site down: no failure (no sync alarm), the new site's answer is still relayed
answers.clear(); net.down = {OLD}; net.rows = {NEW: [row("q3")], OLD: []}; st = {}; opens = {REPO: {"q3"}}
assert CM.pull(opens, CONF, st) is False and answers == [("q3", "כן", "console")]
net.down = {NEW}; assert CM.pull({REPO: set()}, CONF, {}) is True, "the new site unreadable IS a failure"
net.down = set()
# no old_* in console.json: the old site is never asked
net.calls.clear(); net.rows = {NEW: [], OLD: [row("q9")]}; answers.clear()
CM.pull({REPO: {"q9"}}, {k: v for k, v in CONF.items() if not k.startswith("old_")}, {}); assert not any(site == OLD for _, site, _, _ in net.calls) and not answers

# a merge-card tap on the old site: the head is checked as always, the receipt goes to the OLD site with the old push key
text = M.question(7, H1, "Tier R rule", "VERDICT: PASS", REPO); st = {}; CM.remember_cards(st, [{"key": "card1", "text": text}], REPO)
answers.clear(); net.receipts.clear(); net.rows = {NEW: [], OLD: [row("card1", M.OK)]}
assert CM.pull({REPO: {"card1"}}, CONF, st) is False and answers == [("card1", M.OK, "console")], answers
pr["v"] = ("MERGED", H1); assert CM.receipts(CONF, st) is False
assert net.receipts == [(OLD, "OPK", "merged")], net.receipts
net.receipts.clear(); CM.receipts(CONF, st); assert not net.receipts, "once"
# a tap that is stale on the old site is refused with a receipt on the old site
pr["v"] = ("OPEN", "b" * 40); st = {}; CM.remember_cards(st, [{"key": "card1", "text": text}], REPO); answers.clear(); net.rows = {NEW: [], OLD: [row("card1", M.OK)]}
CM.pull({REPO: {"card1"}}, CONF, st); assert not answers and net.receipts and net.receipts[-1][0] == OLD and net.receipts[-1][2] == "refused", net.receipts
print("OK console old-site relay")
