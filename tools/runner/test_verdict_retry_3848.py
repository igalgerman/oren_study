"""#3848: a review that ends with an unknown verdict word (GREEN text, BLUE, RED, OK) is asked again once; blocked only if the second is unknown too.
Run: python3 tools/runner/test_verdict_retry_3848.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run")
import runner as R

def seq(*answers):
    it = iter(answers); calls = []
    def once(): calls.append(1); return next(it)
    return once, calls

# 1. unknown first word, valid second: asked again once, the second answer wins
once, calls = seq(("body1", "VERDICT: OK"), ("body2", "VERDICT: PASS"))
assert R.review_ask_again(once) == ("body2", "VERDICT: PASS") and len(calls) == 2
# 2. unknown twice: asked only once more, the unknown line is returned (never a pass)
for w in ("OK", "GREEN fine", "BLUE", "RED"):
    once, calls = seq(("a", f"VERDICT: {w}"), ("b", f"VERDICT: {w}"))
    rv, v = R.review_ask_again(once)
    assert len(calls) == 2 and R.parse_verdict(v)[0] == "none", w
# 3. a known verdict (all four) is not asked again
for v in ("VERDICT: PASS", "VERDICT: PASS-NOTES x", "VERDICT: PURPLE q? hold", "VERDICT: FIX a"):
    once, calls = seq(("a", v)); assert R.review_ask_again(once) == ("a", v) and len(calls) == 1
# 4. no verdict line at all is not an unknown word: not asked again here
once, calls = seq(("a", "")); assert R.review_ask_again(once) == ("a", "") and len(calls) == 1
# 5. the prompt lists the four allowed words next to the colour rules
p = R.remote_review_prompt(1, 2)
assert all(w in p for w in ("PASS", "PASS-NOTES", "PURPLE", "FIX")) and "never the colour name" in p
print("ok")
