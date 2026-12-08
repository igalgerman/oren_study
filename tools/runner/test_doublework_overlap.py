"""#2881: overlap of an issue with in-progress items; owner_task follow-up needs --same-task."""
import sys, os
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(__file__))
import doublework as D, owner_task as O
a = "Change tools/runner/rereview.py and docs/agents/flow-runner.md"
assert D.files_of(a) == {"tools/runner/rereview.py", "docs/agents/flow-runner.md"}
assert "#7" in D.overlap_why(1, a, [(7, "touches tools/runner/rereview.py too")])
assert D.overlap_why(1, a, [(7, "touches oren2/talents.js")]) == ""
assert D.overlap_why(1, a, [(1, a)]) == ""          # itself never
assert D.overlap_why(1, "no files here", [(7, a)]) == ""
# follow-up: refused without --same-task, sent with it
assert O.main(["follow-up", "9", "add this too"]) == 2
assert O.main(["follow-up", "9", "--same-task", "add this too", "--dry"]) == 0
print("ok")
