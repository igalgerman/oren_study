"""#4587 fix round 4: answers_tick and orphan_tick were the slowest steps (20-73 s and up to 135 s).
Run: python3 tools/runner/test_4587_local_cost.py"""
import os, sys, json, tempfile, time
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakegh; fakegh.install()
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ

tmp = Path(tempfile.mkdtemp())

# ---------- 1. answers_tick: owner_q's comment cache file is parsed ONCE while it is unchanged ----------
# Every comments() call re-read and re-parsed the whole owner_q_comments.json (every issue ever read, several MB): one retire pass did it
# hundreds of times (each open card reads every gated issue, the pinned questions issue and all its archives).
reads = {"n": 0}
_P = type(OQ.CACHE)
class CountedPath(_P):
    def read_text(self, *a, **k):
        reads["n"] += 1
        return super().read_text(*a, **k)
OQ.CACHE = CountedPath(str(tmp / "oq_cache.json")); OQ.CACHE_TTL = 60
c = lambda body: {"body": body, "createdAt": "2030-01-01T00:00:00Z", "url": "u", "author": {"login": "oren-study-bot"}}
for n in (10, 11, 12): OQ._store(n, [c(f"comment of {n}")])
reads["n"] = 0
for _ in range(20):
    for n in (10, 11, 12): assert OQ.comments(n)[0]["body"] == f"comment of {n}"
assert reads["n"] <= 1, f"60 cached reads parsed the cache file {reads['n']} times"
# a caller that changes its list never changes what the next reader gets
OQ.comments(10).append(c("not on GitHub"))
assert len(OQ.comments(10)) == 1
# our own write (touch) and a write by another process (a new file) are seen at once
OQ.touch(11)
assert OQ._cached(11) is None and OQ._cached(10) is not None
other = json.loads(Path(str(OQ.CACHE)).read_text(encoding="utf-8"))
other[OQ._ck(10)] = {"ts": time.time(), "comments": [c("written by another process")]}
Path(str(OQ.CACHE)).write_text(json.dumps(other), encoding="utf-8")
assert OQ.comments(10)[0]["body"] == "written by another process"
Path(str(OQ.CACHE)).unlink()
assert OQ._cached(10) is None, "no file: nothing is served from an old parse"
print("ok #4587 owner_q cache parsed once per file version")

# ---------- 2. answers_tick: repost_lost's cost grows with the comments, not cards x bot lines ----------
# For every merge-OK card ever posted (pinned issue + archives) it searched every App-bot comment with a new regex: 400 cards x 800 lines = seconds of
# pure Python per pass, holding the GIL, and it grew with each card.
import merge_ok as MO

class Comment(dict):
    """a comment that counts how often its body is looked at"""
    looks = 0
    def get(self, k, *a):
        if k == "body": Comment.looks += 1
        return super().get(k, *a)

def bot(body): return Comment(body=body, createdAt="2030-01-01T00:00:00Z", url="u", author={"login": "oren-study-bot"})

def history(n):
    """n merge-OK cards on issues 1000.., each closed by the runner (`retired:`, never an owner answer), so no card has a line to repost."""
    qcs, keys = [], []
    for i in range(n):
        text = MO.question(5000 + i, f"{i:040x}", "t", "PASS", R.cur_repo()); key = OQ.key_of(f"#{1000 + i}", text); keys.append(key)
        qcs.append(bot(f"**#{1000 + i}**\n**שאלה:** {text}\n\n<!-- owner-q:{key} -->\n<!-- gates: #{1000 + i} -->\n{OQ.MARK}"))
        qcs.append(bot(f"ANSWERED owner-q:{key} retired: PR is merged\n{OQ.MARK}"))
    return qcs, keys

def looks_per_comment(n):
    qcs, _ = history(n); Comment.looks = 0
    assert OQ.repost_lost(qcs=qcs, read=lambda i: [], post=lambda i, t: None, log=lambda m: None) == []
    return Comment.looks / len(qcs)

small, big = looks_per_comment(20), looks_per_comment(200)
assert big <= small + 1, f"body looks per comment grew with the card count: {small:.0f} at 20 cards, {big:.0f} at 200"
assert big <= 12, big
# the same lost record is still found among all of them (his console answer, the record missing on the gated issue) and reposted once
qcs, keys = history(200)
i = 7; key, head = keys[i], f"{i:040x}"
qcs.append(bot(f"ANSWERED owner-q:{key} {MO.OK}\n{OQ.MARK}"))
OQ.STATE = tmp / "state.json"
MO.note_answer(5000 + i, head, MO.OK, key, via=MO.CONSOLE_VIA[0])
sent = []
assert OQ.repost_lost(qcs=qcs, read=lambda n: [], post=lambda n, t: sent.append((n, t)), log=lambda m: None) == [(1000 + i, key)], sent
assert len(sent) == 1 and sent[0][0] == 1000 + i and MO.OK in sent[0][1], sent
# console proof but no bot ANSWERED line for that key: nothing is reposted (the line is still required)
assert OQ.repost_lost(qcs=qcs[:-1], read=lambda n: [], post=lambda n, t: sent.append((n, t)), log=lambda m: None) == [] and len(sent) == 1
print("ok #4587 repost_lost linear")
