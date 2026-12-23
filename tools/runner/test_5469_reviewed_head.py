"""#5475 (was #5469): a review comment counts for the commit it reviewed, even when it also names an earlier one (PR #5157: the PASS on the current head was
dropped because "since the last reviewed head (old)" was read as the reviewed head). Run: python3 tools/runner/test_5469_reviewed_head.py"""
import os, sys, tempfile, pathlib
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import hand_review as H, review_log as RL, runner as R, trust

NEW, OLD = "98c08af2" + "0" * 32, "6e4c0165" + "0" * 32
BEFORE, AFTER = "2026-12-23T10:00:00Z", "2026-12-23T14:00:00Z"
def cm(text, at=AFTER): return {"author": {"login": trust.BOTS[0]}, "createdAt": at, "body": text + "\n\nVERDICT: PASS"}
def on(text, head, head_time=BEFORE, at=AFTER): return R.head_verdict([cm(text, at)], head_time, head) != ""

# 1. the #5157 wording: the opening "at <head>" wins over the earlier head
w1 = "Re-review of #5157 (issue #5110) at 98c08af2, round 6. I read the whole diff again. Since the last reviewed head (6e4c0165) one line differs."
assert on(w1, NEW) and not on(w1, OLD)
# 2. the short wording, also with markdown around it
for w2 in ("Re-review at 98c08af2, since the last reviewed head (6e4c0165) the patch changed.",
           "## Re-review at `98c08af2`\nPrevious head 6e4c0165.", "**Review** of #7 at head 98c08af2. The earlier commit 6e4c0165 was fine."):
    assert on(w2, NEW) and not on(w2, OLD), w2
# 3. only an older head named: never the new head, even when posted after it, and no time fallback
for w3 in ("Review at 6e4c0165.", "Since the last reviewed head (6e4c0165) nothing else changed.", "Compared with the previous head `6e4c0165`.",
           "The last reviewed commit was 6e4c0165.", "Delta from the previously reviewed head: 6e4c0165."):
    assert not on(w3, NEW), w3
# 3b. an opening that only points back ("since the last reviewed head at <old>") is not the reviewed head
w3b = "Review of the changes since the last reviewed head at 6e4c0165. Head 98c08af2."
assert on(w3b, NEW) and not on(w3b, OLD)
# 4. no sha named: by its time; "head <sha>" counts for that sha only
assert on("Looks good.", NEW) and not on("Looks good.", NEW, head_time=AFTER, at=BEFORE)
assert on("Checked head 98c08af2.", NEW, head_time=AFTER, at=BEFORE) and not on("Checked head 98c08af2.", OLD)

# 5. hand_review logs the first wording on the right head
def settle(text, head):
    d = pathlib.Path(tempfile.mkdtemp(prefix="hr-"))
    H.note(5157, head, 5110, "opus", "medium", "hand", since=BEFORE, runs=d)
    H.settle(5157, [cm(text)], head_now=head, runs=d)
    return [(r["head"], r["verdict"]) for r in RL.rows(d)]
assert settle(w1, NEW) == [(NEW, "pass")], settle(w1, NEW)
assert settle(w1, OLD) == []
assert settle("Since the last reviewed head (6e4c0165) nothing else changed.", NEW) == []
print("ok #5475 the reviewed head is read from 'at <sha>', never from an earlier head")
