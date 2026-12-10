# #2454: resolve step keeps main's run.sh / budget.txt and blocks a push with missing suite names. python3 tools/runner/test_resolve_guard.py
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["OREN_TEST"] = "1"
import resolve_guard as G, runner as R
MAIN = 'SUITES=(a "b desktop" c)\nif [ "${FULL:-}" = 1 ]; then SUITES+=("playthrough desktop"); fi\nx\n'
OLD = 'SUITES=(a "b desktop" c)\nx\n'
BUD = "default 60\na 5\nb-desktop 5\nplaythrough-desktop 300  # why\n"
# 1) the prompt text carries the rule and the check, in both resolve prompts, not in the CI-fix prompt
for p in (R.resolve_prompt(7, ["a"]), R.remote_resolve_prompt(7, ["a"])):
    assert "keep main's version of oren2/tests/run.sh and oren2/tests/budget.txt" in p and "unless the issue is about them" in p and "resolve_guard.py" in p, p
assert "keep main's version" not in R.remote_resolve_prompt(7, ["t"], ci=True)
# 2) names: every budget suite must exist in run.sh; the missing ones are named
assert G.suite_names(MAIN) == {"a", "b-desktop", "c", "playthrough-desktop"}
assert G.problems(MAIN, BUD, MAIN) == []
bad = G.problems(MAIN, BUD + "gone-suite 5\n", MAIN)
assert len(bad) == 1 and "gone-suite" in bad[0], bad
# 3) a branch with the OLD run.sh (FULL line lost) is blocked, naming the playthrough suite and the lost line
bad = G.problems(OLD, BUD, MAIN)
assert any("playthrough-desktop" in b for b in bad) and any("lost main's FULL=1 line" in b for b in bad), bad
# a branch whose issue is about run.sh keeps its own change (no main comparison; budget names still checked)
own = OLD.replace("c)", "c d)"); assert G.about_run_sh("change oren2/tests/run.sh to add suite d") and not G.about_run_sh("fix a button")
assert G.problems(own, "default 60\nd 5\n", MAIN, about_run_sh=True) == []
# 3b) #2455: suites in tests/suites-extra.txt (one per line, merge=union so lane PRs do not conflict) count as run.sh suites
assert G.suite_names(MAIN, "new-one\n# note\nsecond suite\n\n") == {"a", "b-desktop", "c", "playthrough-desktop", "new-one", "second-suite"}
assert G.problems(MAIN, BUD + "new-one 5\n", MAIN, extra="new-one\n") == []
assert any("new-one" in b for b in G.problems(MAIN, BUD + "new-one 5\n", MAIN))
# 4) the CLI on the real repo files is green and refuses unknown flags
assert G.main(["--check"]) == 0
assert G.main(["--bogus"]) == 2 and G.main(["--issue-file"]) == 2
print("RESULT resolve_guard ok")
