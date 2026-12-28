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

# ---------- 3. orphan_tick (first in the loop to read the open-PR list): the per-PR reads of one refill run a few at once ----------
# A refill asks one `gh pr view` per PR whose heavy fields are not reusable, one after another: with ~25 open PRs over 100 s, paid by the first
# step that reads (and waited for by the next reader). Same reads, same data; only the waiting overlaps.
import threading, ghcache, repos, remote, pr_list as PL
FIELDS = "number,updatedAt,headRefOid,comments,statusCheckRollup"

class Hub:
    """a GitHub that refuses the heavy list and answers each `pr view`; counts the views open at the same time and notes each worker's context"""
    def __init__(self, n, bad=()):
        self.n, self.bad, self.lock, self.now, self.peak, self.views, self.ctx = n, set(bad), threading.Lock(), 0, 0, [], set()
    def __call__(self, *a):
        if a[:2] == ("pr", "list"):
            f = a[a.index("--json") + 1].split(",")
            if "comments" in f: return 1, "GraphQL: exceeds the maximum limit of 500,000 nodes"
            return 0, json.dumps([{**{x: [] for x in f}, "number": i, "updatedAt": "T", "headRefOid": f"{i:040x}", "mergeStateStatus": "CLEAN"} for i in range(1, self.n + 1)])
        with self.lock: self.now += 1; self.peak = max(self.peak, self.now); self.views.append(int(a[2]))
        self.ctx.add((ghcache.tick_cap(), repos.pr_repo(), ghcache.in_merge_reads(), remote.step_cancelled()))
        time.sleep(0.05)
        with self.lock: self.now -= 1
        if int(a[2]) in self.bad: return 1, "boom"
        return 0, json.dumps({x: [{"of": int(a[2])}] for x in a[a.index("--json") + 1].split(",")})

def fresh(): PL._heavy.clear(); PL._small["until"] = 0.0

fresh(); hub = Hub(12); t0 = time.time()
with R.tick_mode(33), repos.in_repo("o/game"), ghcache.merge_reads(): got = PL.read(hub, FIELDS)
assert [p["number"] for p in got] == list(range(1, 13)) and all(p["comments"] == [{"of": p["number"]}] for p in got), "each PR keeps its own data, list order kept"
assert sorted(hub.views) == list(range(1, 13)), ("one view per PR, no more", hub.views)
assert 2 <= hub.peak <= PL.WORKERS, ("views open at once", hub.peak)
assert time.time() - t0 < 12 * 0.05, "the waits overlap"
assert hub.ctx == {(33, "o/game", True, False)}, ("each worker reads with the caller's tick bound, PR repo and merge mark", hub.ctx)
# an abandoned watchdog step: its workers see the cancel flag too
fresh(); hub = Hub(6); ev = threading.Event(); ev.set(); ghcache._TICK.cancel = ev
try: PL.read(hub, FIELDS)
finally: ghcache._TICK.cancel = None
assert {c[3] for c in hub.ctx} == {True}, hub.ctx
# one PR unreadable -> the whole read is unreadable (never "no data"), and the rest is not asked for
fresh(); hub = Hub(40, bad={1})
assert PL.read(hub, FIELDS) is None and len(hub.views) < 40, (len(hub.views),)
print("ok #4587 pr_list refill runs a few views at once")

# ---------- 4. orphan_tick: an unreadable open-PR list is tried ONCE per run, not once per in-progress issue ----------
import watchdog as W, lanes
PL._heavy.clear(); PL._small["until"] = 0.0
listed = []
def refused(cmd, *a, **k):
    if "list" in [str(x) for x in cmd[:4]] or "/pulls?" in " ".join(map(str, cmd)): listed.append(cmd)
    return 1, "refused (test)"
R.run = refused
def orphan_reads(count):
    issues = [{"number": n, "labels": [{"name": "in-progress"}], "title": "t", "createdAt": "2030-01-01T00:00:00Z", "comments": []} for n in range(200, 200 + count)]
    ghcache.load = ghcache.view = lambda *a, **k: {"open": issues}
    for n in range(200, 200 + count): (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True); (R.RUNS / str(n) / "where").write_text("remote")
    looked = []; R.resume_lookup = lambda n: looked.append(n)
    W._pr_snap_reset(); W._in_tick["on"] = True; W._orphan["last"] = 0; listed.clear()
    W.orphan_tick([])
    assert looked == list(range(200, 200 + count)), ("every issue is still looked up (unknown is never 'no PR')", looked)
    return len(listed)
one, ten = orphan_reads(1), orphan_reads(10)
assert one >= 1 and ten == one, f"the failed list was read {ten} times for 10 issues, {one} for 1"
print("ok #4587 orphan_tick: a failed snapshot read is not repeated per issue")
