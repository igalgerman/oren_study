"""#5177: polish notes 5-8 (review of PR #4919). Fake clock and fake gh, no sleeping, no GitHub.
Run: python3 tools/runner/test_5177_polish.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5177-"); os.environ["OREN_TEST"] = "1"
import runner as R
import lane_count
import precheck as P, narrow_fix as NF

# note 5: the verb 'live' ("the scripts live in ...") is no live step; the adverb still is (#4870)
acc = lambda t: "## Acceptance\n- [ ] " + t + "\n"
for t in ("the scripts live in tools/runner", "the state files live on the PC", "old lines live after the header"):
    assert P.needs_refs([], acc(t)) == "", ("verb live", t)
for t in ("the fix is live on the site", "the lines are live after the deploy", "the card goes live on merge", "the page is live (on the site) and readable"):
    assert P.needs_refs([], acc(t)), ("adverb live", t)

# note 6: a SKILLS-USED comment alone does not end the wait: a TOKENS line posted a little later is still read
BYP = f"RESULT: DONE https://github.com/o/r/pull/9 ({R.remote.BY_PR})"
clock = [0]; sl = lambda s: clock.__setitem__(0, clock[0] + s); ck = lambda: clock[0]
skills = "SKILLS-USED: tdd"; tokens = "TOKENS: input=1 output=1 cache_read=1"
feed = [[skills], [skills, tokens]]
got = R.token_grace({"state": "done", "line": BYP, "comments": []}, lambda: {"comments": feed.pop(0) if len(feed) > 1 else feed[0]}, sl, ck, grace_s=300)
assert got["comments"] == [skills, tokens] and clock[0] < 300, (got, clock)
clock[0] = 0      # no TOKENS at all: the SKILLS-USED comment is still returned when the grace ends
got = R.token_grace({"state": "done", "line": BYP, "comments": []}, lambda: {"comments": [skills]}, sl, ck, grace_s=300)
assert got["comments"] == [skills] and clock[0] == 300, (got, clock)

# note 7: the real call site clears log_fix_first's memory when no fix round waits
calls = []; orig = (R.log_fix_first, lane_count.fix_waiters)
R.log_fix_first = calls.append; lane_count.fix_waiters = lambda *a, **k: {}
R.pass_choice([], 1, 1, {"stop": False}, 0, set())
assert calls == [[]], calls
calls.clear(); R._COUNT_ONLY.v = True
R.pass_choice([], 1, 1, {"stop": False}, 0, set())
assert calls == [], "a count-only pass never touches the log memory"
R._COUNT_ONLY.v = False; R.log_fix_first, lane_count.fix_waiters = orig

# note 8: the Fixes/Refs issue read names the repo
cmds = []; orig_gh = P._gh
P._gh = lambda cmd: (cmds.append(cmd), (0, '{"labels": [], "body": ""}'))[1]
assert NF._link_word(7, repo="o/r") == "Fixes" and cmds[-1][-2:] == ["--repo", "o/r"], cmds
NF._link_word(7); assert "--repo" not in cmds[-1], cmds
assert "_link_word(a[\"issue\"], info, repo)" in open(NF.__file__, encoding="utf-8").read(), "run_actions passes its repo on"
P._gh = orig_gh
print("ok #5177 polish")
