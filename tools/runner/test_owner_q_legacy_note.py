"""#4882 a merge-OK answer note written before notes kept `via` (#4790) may still repair its lost record, narrowly.
The exception is ONE record (PR 4627's card, its head, OK, the note's time, OQ.LEGACY); the test points LEGACY at its fake card.
Acceptance:
 1. repost_lost posts the record for an old note without via that matches a real merge-ok card key + head + OK option;
    the same note shape with an unknown key, another head or a 'not now' answer is still skipped.
 2. a relayed answer without a channel (a note written after notes kept `via`, or no card key match) is still refused.
 one-time: the legacy exception reposts a head once; a record lost again is not reposted from the old note.
Run: python3 tools/runner/test_owner_q_legacy_note.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M

BOT = {"login": "oren-study-bot"}
PR, ISSUE, HEAD, OTHER = 4627, 3913, "a" * 40, "b" * 40
OLD = M.VIA_SINCE - 86400          # 19 Dec: before notes kept `via`
NEW = M.VIA_SINCE + 60             # after: a note with no channel is a relayed answer

def card(head=HEAD):
    q = M.question(PR, head, "t", "VERDICT: PASS", "o/r", "area", plain="")
    key = OQ.key_of(f"#{ISSUE}", q)
    return key, {"body": OQ.body(key, f"#{ISSUE}", q, gates=(ISSUE,)), "author": BOT, "createdAt": "2030-01-01T00:00:00Z"}

def answered(key, text):
    return {"body": f"ANSWERED owner-q:{key} {text}\n{OQ.MARK}", "author": BOT, "createdAt": "2030-01-01T00:01:00Z"}

class World:
    def __init__(self, qcs, note):
        """note = (head, answer, key, at): the local merge_answers note, written with no `via` at time `at`."""
        st = OQ._state()
        for k in ("lost_ok", "merge_answers", "legacy_reposted"): st.pop(k, None)
        OQ._save(st)
        head, answer, key, at = note
        M.note_answer(PR, head, answer, key)                            # no via: the shape of a note written before #4790
        st = OQ._state(); st["merge_answers"][f"{PR}:{head}"]["at"] = at; OQ._save(st)
        self.qcs = qcs; self.issues = {ISSUE: []}; self.posts = []; self.logs = []
    def read(self, n): return self.issues.get(n, [])
    def post(self, n, text):
        self.posts.append((n, text)); self.issues.setdefault(n, []).append({"body": text, "author": BOT, "createdAt": "2030-01-01T00:02:00Z"}); return True
    def repair(self): return OQ.repost_lost(qcs=self.qcs, read=self.read, post=self.post, log=self.logs.append)
    def state(self): return OQ.merge_state(ISSUE, self.issues[ISSUE], self.qcs)

assert OQ.LEGACY["pr"] == "4627" and OQ.LEGACY["key"] == "a95992af7467" and OQ.LEGACY["head"].startswith("ac38317") and len(OQ.LEGACY["head"]) == 40
assert OQ.LEGACY["at"][1] < M.VIA_SINCE, "the one record is from before notes kept via"
key, c = card()
OQ.LEGACY = {"pr": str(PR), "head": HEAD, "key": key, "at": (OLD - 60, OLD + 60)}   # the test's card stands in for PR 4627's

# ---- 1) the old note without via: same card key + head + OK -> reposted through the normal path, the gate opens ----
key, c = card()
w = World([c, answered(key, M.OK)], (HEAD, M.OK, key, OLD))
assert w.state() == "closed", w.state()
assert w.repair() == [(ISSUE, key)], (w.posts, w.logs)
assert OQ.record_answer(w.posts[0][1]) == (key, M.OK), w.posts
assert w.state() == "open", w.state()
assert any("#4882" in l and key in l for l in w.logs), w.logs
assert w.repair() == [] and len(w.posts) == 1, "a second repair posts nothing"

# one-time: the record is lost again -> the old note is not used a second time
w.issues[ISSUE] = []
assert w.repair() == [] and len(w.posts) == 1, "legacy exception is one-time"

# the same note shape is skipped with an unknown key, another head or a 'not now' answer
w = World([c, answered(key, M.OK)], (HEAD, M.OK, key, OLD + 3600))                # same card, head, OK, but another note time
assert w.repair() == [] and not w.posts and w.state() == "closed"
k2, c2 = card(OTHER)                                                              # a second old card of the same shape: another key + head
w = World([c2, answered(k2, M.OK)], (OTHER, M.OK, k2, OLD))
assert w.repair() == [] and not w.posts, "only the one LEGACY record, not any old note"
w = World([c, answered(key, M.OK)], (HEAD, M.OK, "0" * 12, OLD))                  # unknown key (not this card)
assert w.repair() == [] and not w.posts and w.state() == "closed"
w = World([c, answered(key, M.OK)], (OTHER, M.OK, key, OLD))                      # a note of another head
assert w.repair() == [] and not w.posts
w = World([c, answered(key, M.LATER)], (HEAD, M.LATER, key, OLD))                 # 'not now' is not the OK option
assert w.repair() == [] and not w.posts
w = World([c, answered(key, M.LATER)], (HEAD, M.OK, key, OLD))                    # the line says 'not now', the note says yes
assert w.repair() == [] and not w.posts

# ---- 2) the strict rule holds: a note with no channel written after notes kept `via` is a relayed answer -> refused ----
w = World([c, answered(key, M.OK)], (HEAD, M.OK, key, NEW))
assert w.repair() == [] and not w.posts and w.state() == "closed"
w = World([c, answered(key, M.OK)], (HEAD, M.OK, "", OLD))                        # a relayed note with no card key: no match
assert w.repair() == [] and not w.posts
print("test_owner_q_legacy_note: OK")
