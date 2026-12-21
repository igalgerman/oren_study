"""#4476: a diagnosis issue ("Diagnosis: #n hit the agent-run cap") whose comments carry a `RESULT: DONE <answer>` is closed with a one-line comment; one without stays open.
Run: python3 tools/runner/test_diag_close.py"""
import os; os.environ["OREN_TEST"] = "1"
import diag_close as D

T = "Diagnosis: #4343 hit the agent-run cap"
DONE = "Cause: spec too big.\n\nRESULT: DONE re-specced #4343, unblocked it"

# --- the rule (pure)
assert D.answered(T, [DONE])                                              # answered: close
assert not D.answered(T, [])                                             # no comments: stays open
assert not D.answered(T, ["Looking into it", "STATUS: reading the PR"])  # no answer yet: stays open
assert not D.answered(T, ["RESULT: DONE"]), "a bare DONE has no answer"
assert not D.answered(T, [DONE, "RESULT: STUCK cannot read the PR"]), "the last RESULT line decides"
assert not D.answered(T, [DONE, "QUESTION: which option?"]), "an open question after the answer keeps it open"
assert D.answered(T, ["RESULT: STUCK x", DONE]), "a later DONE answers it"
assert not D.answered("Fix the menu", [DONE]), "only diagnosis issues"
assert not D.answered(T, [DONE, D.CLOSE_NOTE]), "closed once by us: a reopened issue stays open (the owner reopened it)"

# --- the sweep: closes only the answered ones, one comment each
issues = [{"number": 1, "title": T, "comments": [DONE]}, {"number": 2, "title": T, "comments": ["working"]},
          {"number": 3, "title": "Other", "comments": [DONE]}, {"number": 4, "title": T, "comments": [DONE, D.CLOSE_NOTE]}]
calls = []
closed = D.sweep(issues, lambda n, text: calls.append((n, text)))
assert closed == [1], closed
assert calls == [(1, D.CLOSE_NOTE)], calls
assert D.CLOSE_NOTE.count("\n") == 0 and "RESULT: DONE" in D.CLOSE_NOTE and "eopen" in D.CLOSE_NOTE   # one line, says it can be reopened
print("test_diag_close: ok")
