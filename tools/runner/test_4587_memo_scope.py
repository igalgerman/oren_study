"""#4587: a write inside the watchdog clears only the memo reads it can change (the disk cache's rule, #1246), not every read of every step.
Before: ANY write in any thread (a comment, a label) wiped the whole tick memo, so steps in one pass kept re-reading the same PRs and issues
(conflicts_tick: 89 gh calls, 0 memo hits). Run: python3 tools/runner/test_4587_memo_scope.py"""
import os, tempfile, sys; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, ghcache as G

calls = []
def fake_call(cmd, raw, now=None, sleep=None, alt=None, who="app"):   # what reaches GitHub (cache, REST, identities) is not this test's subject
    calls.append(tuple(cmd)); return 0, "x"
G._call = fake_call
def read(cmd, now): return G.call(list(cmd), lambda: (0, "x"), now=now)
def write(cmd, now): return G.call(list(cmd), lambda: (0, ""), now=now)
def live(cmd):
    """how many real gh calls this read made (0 = answered from the memo)"""
    n = len(calls); read(cmd, 1010.0); return len(calls) - n

PR7 = ("gh", "pr", "view", "7", "--json", "headRefOid,mergeable")
ISS8 = ("gh", "api", "repos/o/r/issues/8/comments")
ISS5 = ("gh", "issue", "view", "5", "--json", "labels")
PR5C = ("gh", "api", "repos/o/r/pulls/5/reviews")
LIST = ("gh", "pr", "list", "--json", "number")
ILIST = ("gh", "issue", "list", "--label", "core", "--limit", "300", "--json", "number")
ALL = (PR7, ISS8, ISS5, PR5C, LIST, ILIST)

def fresh():
    G.memo_clear(); calls.clear()
    for c in ALL: read(c, 1000.0)
    assert len(calls) == len(ALL), calls

G._TICK.cap = 30; G._TICK.nomemo = False

# 1. a comment on issue 5: reads of 5 and every list are read again; reads of other PRs/issues stay in the memo
fresh(); write(("gh", "issue", "comment", "5", "--body", "x"), 1005.0)
assert live(ISS5) == 1 and live(PR5C) == 1, "a read of the written number is read again"
assert live(LIST) == 1 and live(ILIST) == 1, "lists are read again after any write"
assert live(PR7) == 0 and live(ISS8) == 0, "a comment on #5 must not throw away the reads of #7 and #8"

# 2. REST write on a PR path: the same scope
fresh(); write(("gh", "api", "-X", "POST", "repos/o/r/issues/7/labels", "-f", "labels[]=x"), 1005.0)
assert live(PR7) == 1 and live(ISS8) == 0 and live(ISS5) == 0

# 3. a new issue changes only lists
fresh(); write(("gh", "issue", "create", "--title", "t", "--body", "b"), 1005.0)
assert live(LIST) == 1 and live(ILIST) == 1 and live(PR7) == 0 and live(ISS5) == 0

# 4. writes whose effect is not one known number clear everything (as before)
for w in (("gh", "pr", "merge", "7", "--squash"),                       # a merge also closes the issues it fixes
          ("gh", "api", "-X", "PUT", "repos/o/r/pulls/7/merge"),
          ("gh", "api", "-X", "PATCH", "repos/o/r/issues/comments/123", "-f", "body=x"),   # a comment edit: number unknown
          ("gh", "label", "create", "x"),
          ("gh", "api", "graphql", "-f", "query=mutation { x }")):
    fresh(); write(w, 1005.0)
    assert live(PR7) == 1 and live(ISS8) == 1, f"{w} must clear the whole memo"

# 5. the GAME repo: a write on GAME PR 7 drops the read of PR 7 (same number, conservative), keeps #8
fresh(); write(("gh", "pr", "comment", "7", "--repo", "x/game", "--body", "b"), 1005.0)
assert live(PR7) == 1 and live(ISS8) == 0

# 6. one pass reads many items: the memo does not wipe fresh reads when it grows past its old 500-entry cap
G.memo_clear(); calls.clear()
for i in range(1, 801): read(("gh", "pr", "view", str(i), "--json", "files"), 1000.0)
n = len(calls); read(("gh", "pr", "view", "1", "--json", "files"), 1001.0)
assert len(calls) == n, "a fresh read of the same pass is answered from the memo, also with 800 reads in it"
# ... while answers older than MEMO_S are pruned, so the memo never grows without end
read(("gh", "pr", "view", "9999", "--json", "files"), 1000.0 + G.MEMO_S + 1)
assert len(G._MEMO) <= 801, len(G._MEMO)

G._TICK.cap = None; G.memo_clear()
print("test_4587_memo_scope OK")
