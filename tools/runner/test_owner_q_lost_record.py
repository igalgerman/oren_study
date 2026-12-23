"""#4790 a lost merge-OK answer record is reposted from the trusted bot's ANSWERED line, once, and the gate opens.
Acceptance:
 1. ANSWERED line on the questions issue, no record on the gated issue -> gate closed before, open after the repair; a second repair posts nothing.
 2. the repair posts only when the ANSWERED line was written by the trusted bot, and logs the key.
 review (security): the ANSWERED line alone is no proof (`owner_q.py answered` writes it for any caller): only with the local note of his
    console answer (merge_ok.note_answer, via in CONSOLE_VIA, same key and answer) is the record reposted; a relayed answer never is.
Fake questions issue / gated issue. Run: python3 tools/runner/test_owner_q_lost_record.py"""
import os, re, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M

BOT, OWNER = {"login": "oren-study-bot"}, {"login": "igalgerman"}
PR, ISSUE, HEAD = 4627, 3913, "a" * 40
CARDS = {}

def card(pr=PR, issue=ISSUE, head=HEAD):
    q = M.question(pr, head, "t", "VERDICT: PASS", "o/r", "area", plain="")
    key = OQ.key_of(f"#{issue}", q); CARDS[key] = (pr, head)
    return key, {"body": OQ.body(key, f"#{issue}", q, gates=(issue,)), "author": BOT, "createdAt": "2030-01-01T00:00:00Z"}

def answered(key, text, author=BOT):
    return {"body": f"ANSWERED owner-q:{key} {text}\n{OQ.MARK}", "author": author, "createdAt": "2030-01-01T00:01:00Z"}

class World:
    def __init__(self, qcs, via="console", note=True):
        st = OQ._state(); st.pop("lost_ok", None); st.pop("merge_answers", None); OQ._save(st)       # each case starts with no memo and no note
        for c in qcs:                                                  # the owner's console answer, noted locally (console_mirror.merge_card_answer -> note_answer)
            m = re.match(r"ANSWERED owner-q:([0-9a-f]{12}) (.+)", c.get("body") or "")
            if note and m and m[1] in CARDS: M.note_answer(*CARDS[m[1]], m[2].strip(), m[1], via=via)
        self.qcs = qcs; self.issues = {ISSUE: []}; self.posts = []; self.logs = []
    def read(self, n): return self.issues.get(n, [])
    def post(self, n, text):
        self.posts.append((n, text)); self.issues.setdefault(n, []).append({"body": text, "author": BOT, "createdAt": "2030-01-01T00:02:00Z"}); return True
    def repair(self): return OQ.repost_lost(qcs=self.qcs, read=self.read, post=self.post, log=self.logs.append)
    def state(self): return OQ.merge_state(ISSUE, self.issues[ISSUE], self.qcs)

# ---- 1) the owner's yes (bot ANSWERED line), the record on the gated issue lost: closed -> repair -> open; a second repair posts nothing ----
key, c = card()
w = World([c, answered(key, M.OK)])
assert w.state() == "closed", w.state()
assert w.repair() == [(ISSUE, key)], w.posts
assert len(w.posts) == 1 and w.posts[0][0] == ISSUE and OQ.record_answer(w.posts[0][1]) == (key, M.OK), w.posts
assert w.state() == "open", w.state()
assert w.repair() == [] and len(w.posts) == 1, "a second repair posts nothing"

# a 'not now' is reposted too (it keeps the gate closed: still his answer)
key, c = card(head="b" * 40); w = World([c, answered(key, M.LATER)])
assert w.repair() == [(ISSUE, key)] and w.state() == "closed"

# ---- 2) only the trusted bot's ANSWERED line counts; the key is logged ----
key, c = card(); w = World([c, answered(key, M.OK)]); w.repair()
assert any(key in l and f"#{ISSUE}" in l for l in w.logs), w.logs
w = World([c, answered(key, M.OK, author=OWNER)])                                   # owner login (not the App): no repost
assert w.repair() == [] and not w.posts and w.state() == "closed"
w = World([c, answered(key, M.OK, author={"login": "stranger"})])
assert w.repair() == [] and not w.posts
for runner_text in ("retired: PR #4627 has a new head", M.CLOSED_BY_RUNNER, "", "replaced by a new card (#2589)"):   # the runner's closing lines are never his answer
    w = World([c, answered(key, runner_text)])
    assert w.repair() == [] and not w.posts, runner_text

# ---- review (security): an ANSWERED line with no console proof is never reposted (an agent ran `owner_q.py answered <key> 'מאשר מיזוג'`) ----
key, c = card()
w = World([c, answered(key, M.OK)], note=False)                                      # no local note of a console answer
assert w.repair() == [] and not w.posts and w.state() == "closed"
for relayed in ("inspector-chat", "", "slack", "duet"):                             # relayed channels (#2869): never his console
    w = World([c, answered(key, M.OK)], via=relayed)
    assert w.repair() == [] and not w.posts and w.state() == "closed", relayed
for cv in M.CONSOLE_VIA:                                                             # his console page or the chat card: proof
    w = World([c, answered(key, M.OK)], via=cv); assert w.repair() == [(ISSUE, key)], cv
w = World([c, answered(key, M.OK)], note=False); M.note_answer(PR, HEAD, M.LATER, key, via="console")   # the note says 'not now', the line says yes
assert w.repair() == [] and not w.posts
w = World([c, answered(key, M.OK)], note=False); M.note_answer(PR, HEAD, M.OK, "0" * 12, via="console")  # the note is of another card
assert w.repair() == [] and not w.posts

# a record already there (posted by the App): nothing; an unreadable gated issue: nothing (next tick reads again)
w = World([c, answered(key, M.OK)]); w.issues[ISSUE] = [{"body": OQ.answer_body(key, M.OK, "console"), "author": BOT, "createdAt": "x"}]
assert w.repair() == [] and not w.posts
w = World([c, answered(key, M.OK)]); w.read = lambda n: None
assert w.repair() == [] and not w.posts
# a plain (non merge-OK) card is out of scope: never reposted from an ANSWERED line
q = "plain question"; k2 = OQ.key_of(f"#{ISSUE}", q)
w = World([{"body": OQ.body(k2, f"#{ISSUE}", q, gates=(ISSUE,)), "author": BOT}, answered(k2, M.OK)])
assert w.repair() == [] and not w.posts
assert OQ.repost_lost(qcs=None, read=w.read, post=w.post, log=w.logs.append) == [], "unreadable questions issue: nothing"
print("test_owner_q_lost_record: OK")
