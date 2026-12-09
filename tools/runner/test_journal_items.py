#!/usr/bin/env python3
"""#2782 (epic 2756) the journal keeps cached item info (title, state, labels, last-updated of each issue / PR it mentions), so readers never ask GitHub per item.
Acceptance -> test:
 (1) the store keeps, per mentioned issue and PR, title, state, labels, updated time (+ when it was refreshed), taken from the EXISTING gh_cache snapshot;
 (2) the view (journal_view.build) answers from that cache: with every GitHub path made to explode, build and the pushed payload still work (no request per item);
 (3) stale and missing entries are marked as such, with the time of the last refresh;
 (4) the refresh is one pass over the existing snapshot (no gh call, no new poll), and no secret / body / comment / personal data is cached.
Run: python3 tools/runner/test_journal_items.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, shutil, subprocess
import factory_journal as J, journal_view as JV, journal_items as JI

NOW = 1_800_000_000
def reset():
    shutil.rmtree(os.path.join(TMP, "journal"), ignore_errors=True)
def snap(**k):
    c = {"ts": NOW - 30, "open": [{"number": 10, "title": "Make mission X easier", "state": "OPEN", "updatedAt": "2027-01-15T07:59:00Z", "labels": [{"name": "pack"}, {"name": "P1"}],
                                    "body": "SECRET BODY TEXT", "comments": [{"body": "a comment"}]}],
         "closed": [{"number": 11, "title": "Old thing", "state": "CLOSED", "updatedAt": "2027-01-14T07:00:00Z", "labels": []}],
         "prs": [{"number": 20, "title": "Fixes #10", "state": "MERGED", "updatedAt": "2027-01-15T07:58:00Z", "labels": [{"name": "core"}], "headRefName": "lane/10"}]}
    c.update(k); return c
def ev(i, **k): return J.append(runs=TMP, **{"source": "runner", "event": "work_started", "ts": NOW - 600 + i, **k})

reset()
ev(1, task=10); ev(2, task=11); ev(3, task=99)                                   # 99 is in no snapshot
ev(4, source="review", event="review_done", detail={"pr": 20, "kind": "first"})

# ---- 1. the store keeps title, state, labels, updated, refreshed per mentioned issue and PR
assert JI.mentioned(TMP, NOW) == [10, 11, 20, 99], JI.mentioned(TMP, NOW)
n = JI.refresh(TMP, NOW, cache=snap())
assert n == 3, "three of the four numbers are in the snapshot"
st = json.loads((JI.path(TMP)).read_text(encoding="utf-8"))
it = st["items"]["10"]
assert it["title"] == "Make mission X easier" and it["state"] == "open" and it["labels"] == ["pack", "P1"] and it["kind"] == "issue", it
assert isinstance(it["updated"], int) and it["refreshed"] == NOW, it
assert st["items"]["20"]["kind"] == "pr" and st["items"]["20"]["state"] == "merged" and st["items"]["11"]["state"] == "closed"
assert "99" not in st["items"], "an unknown number is not invented"
raw = json.dumps(st)
assert "SECRET BODY TEXT" not in raw and "a comment" not in raw and "lane/10" not in raw, "only title, state, labels, updated: no body, comment or branch"

# ---- 2. the view answers from the cache: every GitHub path explodes
def boom(*a, **k): raise AssertionError("a GitHub request was made")
real = (subprocess.run, subprocess.Popen, subprocess.check_output)
subprocess.run = subprocess.Popen = subprocess.check_output = boom
try:
    import ghcache; real_call = ghcache.call; ghcache.call = boom
    s = JV.build(TMP, NOW + 60, None, None, {})
    body = JV.payload("o/x", s)
finally:
    subprocess.run, subprocess.Popen, subprocess.check_output = real; ghcache.call = real_call
items = {i["n"]: i for i in s["items"]["list"]}
assert set(items) == {10, 11, 20, 99}, items
assert items[10]["t"] == "Make mission X easier" and items[10]["st"] == "open" and items[10]["lb"] == ["pack", "P1"] and items[10]["f"] == "ok" and items[10]["r"] == NOW, items[10]
assert items[20]["k"] == "pr" and items[20]["st"] == "merged"
assert s["items"]["at"] == NOW and body["state"]["items"] == s["items"]

# ---- 3. stale and missing are shown as such, with the time of the last refresh
assert items[99] == {"n": 99, "f": "missing"}, "an item the cache never had is 'missing', no title is invented"
s2 = JV.build(TMP, NOW + JI.STALE_S + 1, None, None, {})
i2 = {i["n"]: i for i in s2["items"]["list"]}
assert i2[10]["f"] == "stale" and i2[10]["r"] == NOW and i2[10]["t"] == "Make mission X easier", "stale keeps the old data and says when it was refreshed"
assert s2["items"]["at"] == NOW, "the time of the last refresh pass"
# an old snapshot (watchdog down) is not used: nothing is refreshed, the entries age
assert JI.refresh(TMP, NOW + 5000, cache=snap(ts=NOW - 4000)) == 0
assert json.loads(JI.path(TMP).read_text(encoding="utf-8"))["items"]["10"]["refreshed"] == NOW
# no store at all: unknown, not 'nothing mentioned'
reset(); ev(1, task=10)
s3 = JV.build(TMP, NOW, None, None, {})
assert s3["items"]["at"] is None and s3["items"]["list"] == [{"n": 10, "f": "missing"}]

# ---- 4. one pass over the existing snapshot; a change of an item changes the digest, a new refresh time alone does not
reset(); ev(1, task=10)
JI.refresh(TMP, NOW, cache=snap())
d1 = JV._digest(JV.build(TMP, NOW, None, None, {}))
JI.refresh(TMP, NOW + 100, cache=snap(ts=NOW + 90))
d2 = JV._digest(JV.build(TMP, NOW + 100, None, None, {}))
assert d1 == d2, "only a new refresh time: no new push"
c = snap(ts=NOW + 190); c["open"][0]["title"] = "New title"; JI.refresh(TMP, NOW + 200, cache=c)
assert JV._digest(JV.build(TMP, NOW + 200, None, None, {})) != d2, "a changed title is a change"
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_items.py"), encoding="utf-8").read()
assert "subprocess" not in src and "gh_run" not in src and "ghcache.call" not in src and "gh(" not in src, "no gh call of its own"
# a secret-looking title or label is refused, not stored
reset(); ev(1, task=10)
c = snap(); c["open"][0]["title"] = "key sk-abcdefghijkl1234"; JI.refresh(TMP, NOW, cache=c)
assert JV.build(TMP, NOW, None, None, {})["items"]["list"] == [{"n": 10, "f": "missing"}], "a title that looks like a credential is not cached"
# the payload cut drops the items first, the push stays within the size
reset()
for i in range(40): ev(i, task=1000 + i)
c = snap(); c["open"] = [{"number": 1000 + i, "title": "T" * 80, "state": "OPEN", "updatedAt": "2027-01-15T07:59:00Z", "labels": [{"name": "L" * 30}] * 5} for i in range(40)]
JI.refresh(TMP, NOW, cache=c)
s4 = JV.build(TMP, NOW, None, None, {})
assert len(s4["items"]["list"]) == JI.MAX_ITEMS
assert JV._size(JV.payload("o/x", s4)["state"]) <= JV.MAX_BYTES
print("ok test_journal_items")
